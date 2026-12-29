import 'dart:async';
import 'dart:convert';

import 'package:audioplayers/audioplayers.dart' as ap;
import 'package:flet/flet.dart';
import 'package:flutter/widgets.dart';
import 'package:just_audio/just_audio.dart';
import 'package:just_audio_background/just_audio_background.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

/// Reproductor con la cola en el lado nativo.
///
/// Con `ft.Audio`, el tema nuevo se aplica en build(), que no corre con la app en segundo plano. Aquí todo va por
/// métodos (subscribeMethods, sin pasar por build) y la cola la recorre just_audio, así que pasa de tema aunque la
/// pantalla esté bloqueada. just_audio_background pone la notificación con título y botones.
class NativeAudioControl extends StatefulWidget {
  final Control? parent;
  final Control control;
  final Widget? nextChild;
  final FletControlBackend backend;

  const NativeAudioControl(
      {super.key,
      required this.parent,
      required this.control,
      required this.nextChild,
      required this.backend});

  @override
  State<NativeAudioControl> createState() => _NativeAudioControlState();
}

class _NativeAudioControlState extends State<NativeAudioControl> {
  late final AudioPlayer player;
  ap.AudioPlayer? _metronome; // aparte de la cola: just_audio_background solo admite un reproductor
  final List<StreamSubscription> _subs = [];
  String _lastState = "";
  int _lastSecond = -1;

  @override
  void initState() {
    super.initState();
    player = widget.control.state["player"] ??
        (widget.control.state["player"] = AudioPlayer());
    _subs.add(player.currentIndexStream.listen((i) {
      if (i != null) _event("index_changed", "$i");
    }));
    _subs.add(player.playerStateStream.listen((s) {
      final name = s.processingState == ProcessingState.completed
          ? "completed"
          : (s.playing ? "playing" : "paused");
      if (name != _lastState) {
        _lastState = name;
        _event("state_changed", name);
      }
    }));
    _subs.add(player.durationStream.listen((d) {
      if (d != null) _event("duration_changed", "${d.inMilliseconds}");
    }));
    _subs.add(player.positionStream.listen((p) {
      if (p.inSeconds != _lastSecond) {
        _lastSecond = p.inSeconds;
        _event("position_changed", "${p.inMilliseconds}");
      }
    }));
    widget.backend.subscribeMethods(widget.control.id, _onMethod);
    widget.control.onRemove.clear();
    widget.control.onRemove.add(_onRemove);
  }

  void _event(String name, String data) {
    widget.backend.triggerControlEvent(widget.control.id, name, data);
  }

  void _onRemove() {
    widget.backend.unsubscribeMethods(widget.control.id);
    for (final s in _subs) {
      s.cancel();
    }
    widget.control.state["player"]?.dispose();
    final metronome = _metronome;
    _metronome = null;
    if (metronome != null) unawaited(metronome.dispose());
    unawaited(WakelockPlus.disable());
  }

  Future<String?> _onMethod(String name, Map<String, String> args) async {
    try {
      switch (name) {
        case "set_queue":
          final items = (jsonDecode(args["items"] ?? "[]") as List)
              .cast<Map<String, dynamic>>();
          final sources = [
            for (final it in items)
              AudioSource.uri(Uri.file(it["path"] as String),
                  tag: MediaItem(
                      id: it["path"] as String,
                      title: (it["title"] as String?) ?? "",
                      artist: it["artist"] as String?,
                      album: it["album"] as String?,
                      // Carátula extraída por Python (cover_art.py); si aún no existe, sale sin imagen
                      artUri: it["art"] == null
                          ? null
                          : Uri.file(it["art"] as String)))
          ];
          await player.setAudioSource(
              ConcatenatingAudioSource(children: sources),
              initialIndex: int.tryParse(args["index"] ?? "") ?? 0);
          if (args["autoplay"] == "true") {
            unawaited(player.play()); // play() acaba cuando se para: no se espera
          }
          return "ok";
        case "play":
          unawaited(player.play());
          return "ok";
        case "pause":
          await player.pause();
          return "ok";
        case "stop":
          await player.stop(); // quita la notificación
          return "ok";
        case "seek":
          await player.seek(
              Duration(milliseconds: int.tryParse(args["position"] ?? "") ?? 0));
          return "ok";
        case "skip_to":
          await player.seek(Duration.zero,
              index: int.tryParse(args["index"] ?? "") ?? 0);
          return "ok";
        case "next":
          await player.seekToNext();
          return "ok";
        case "previous":
          await player.seekToPrevious();
          return "ok";
        case "loop":
          await player.setLoopMode(switch (args["mode"]) {
            "one" => LoopMode.one,
            "queue" => LoopMode.all,
            _ => LoopMode.off,
          });
          return "ok";
        case "metronome_start":
          final metronome = _metronome ??= ap.AudioPlayer();
          // Sin foco de audio: pedirlo pausaría la cola, y tiene que sonar a la vez
          await metronome.setAudioContext(const ap.AudioContext(
              android: ap.AudioContextAndroid(
                  audioFocus: ap.AndroidAudioFocus.none)));
          await metronome.setReleaseMode(ap.ReleaseMode.loop);
          await metronome.play(ap.DeviceFileSource(args["path"] ?? ""));
          return "ok";
        case "metronome_stop":
          await _metronome?.stop();
          return "ok";
        case "keep_awake":
          // Pantalla encendida mientras se sincroniza: con ella apagada Android corta la red (tarea 5 del móvil)
          await WakelockPlus.toggle(enable: args["on"] == "true");
          return "ok";
        case "volume":
          await player.setVolume(double.tryParse(args["value"] ?? "") ?? 1.0);
          return "ok";
      }
    } catch (e) {
      debugPrint("artistos_audio: $name falló: $e");
      _event("error", "$name: $e");
      return "error: $e";
    }
    return null;
  }

  @override
  Widget build(BuildContext context) => const SizedBox.shrink();
}
