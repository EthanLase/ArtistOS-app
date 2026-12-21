import 'dart:io';

import 'package:flet/flet.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:just_audio_background/just_audio_background.dart';

import 'native_audio.dart';

CreateControlFactory createControl = (CreateControlArgs args) {
  switch (args.control.type) {
    case "artistos_audio":
      return NativeAudioControl(
          parent: args.parent,
          control: args.control,
          nextChild: args.nextChild,
          backend: args.backend);
    default:
      return null;
  }
};

/// La plantilla de Flet lo llama antes de runApp, sin esperar. Solo en el móvil: en Windows no hay audio_service.
void ensureInitialized() {
  if (kIsWeb || !(Platform.isAndroid || Platform.isIOS)) {
    return;
  }
  WidgetsFlutterBinding.ensureInitialized();
  JustAudioBackground.init(
    androidNotificationChannelId: 'io.github.ethanlase.artistos.audio',
    androidNotificationChannelName: 'Reproductor',
    androidNotificationOngoing: true,
  ).catchError((Object e) {
    debugPrint("artistos_audio: JustAudioBackground.init falló: $e");
  });
}
