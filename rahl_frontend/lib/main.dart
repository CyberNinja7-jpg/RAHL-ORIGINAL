import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/services.dart';

import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:speech_to_text/speech_to_text.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:permission_handler/permission_handler.dart';

void main() {
  runApp(const RahlApp());
}

const Color background = Color(0xFF080D19);
const Color panel = Color(0xFF111A2B);
const Color accent = Color(0xFF38D9FF);
const Color muted = Color(0xFF8D9BB3);

class RahlApp extends StatelessWidget {
  const RahlApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'RAHL Universal',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: background,
        colorScheme: const ColorScheme.dark(primary: accent, surface: panel),
        fontFamily: 'Arial',
        useMaterial3: true,
      ),
      home: const RahlDashboard(),
    );
  }
}

class RahlChatMessage {
  final String text;
  final bool fromUser;

  const RahlChatMessage(this.text, {required this.fromUser});
}

class RahlDashboard extends StatefulWidget {
  const RahlDashboard({super.key});

  @override
  State<RahlDashboard> createState() => _RahlDashboardState();
}

class _RahlDashboardState extends State<RahlDashboard> {
  static const MethodChannel androidChannel = MethodChannel(
    'com.rahl/android_accessibility',
  );

  static const MethodChannel heyRahlChannel = MethodChannel(
    'com.rahl/hey_rahl',
  );

  static const EventChannel heyRahlEventChannel = EventChannel(
    'com.rahl/hey_rahl_events',
  );

  StreamSubscription<dynamic>? heyRahlSubscription;
  bool heyRahlActive = false;
  bool heyRahlStarting = false;

  bool androidAccessibilityEnabled = false;
  bool androidAccessibilityConnected = false;
  bool androidControlBusy = false;
  String androidControlStatus = 'Android accessibility has not been checked.';
  String androidForegroundPackage = '';
  List<Map<String, dynamic>> androidScreenElements = [];
  final TextEditingController androidTextController = TextEditingController();
  final TextEditingController androidSemanticQueryController =
      TextEditingController();

  String androidSemanticSelector = 'text';
  List<Map<String, dynamic>> androidSemanticMatches = [];

  int selected = 0;

  final TextEditingController messageController = TextEditingController();

  final List<RahlChatMessage> messages = [];

  final HttpClient httpClient = HttpClient()
    ..connectionTimeout = const Duration(seconds: 15);

  String apiBaseUrl = 'http://127.0.0.1:8765';
  String apiToken = '';
  final FlutterSecureStorage secureStorage = const FlutterSecureStorage();
  final TextEditingController serverUrlController = TextEditingController();
  final TextEditingController apiTokenController = TextEditingController();
  bool connectionSaving = false;
  String connectionMessage = 'Configure your RAHL server connection.';

  Map<String, dynamic> proactiveSettings = {
    'enabled': true,
    'mode': 'balanced',
    'quiet_hours_enabled': true,
    'quiet_start': '22:00',
    'quiet_end': '07:00',
    'timezone': 'Africa/Nairobi',
    'cooldown_minutes': 120,
    'minimum_score': 55,
    'interruptions_enabled': false,
  };
  List<Map<String, dynamic>> proactiveOpportunities = [];
  bool proactiveLoading = false;
  bool proactiveSaving = false;
  String proactiveStatus = 'Proactive settings have not been loaded.';

  bool backendOnline = false;
  bool sending = false;

  final SpeechToText speech = SpeechToText();
  final FlutterTts voice = FlutterTts();
  bool voiceAvailable = false;
  bool listeningForCommand = false;
  bool androidVoiceDictationActive = false;
  bool _dictationRestartPending = false;
  bool _dictationResumeHeyRahl = false;
  String _dictationBaseline = '';
  String _dictationPackage = '';
  String _dictationCommitted = '';
  String _dictationInterim = '';
  Future<void> _dictationQueue = Future<void>.value();
  bool voiceAgentRun = false;
  String voiceStatus = 'Voice ready';

  Future<void> _speechQueue = Future<void>.value();
  int _speechGeneration = 0;
  int lastSpokenAgentEventId = 0;

  String backendStatus = 'Connecting to RAHL...';
  String? sessionId;

  final TextEditingController objectiveController = TextEditingController();
  bool agentStarting = false;
  bool agentRunning = false;
  String agentStatus = 'Ready';
  String? agentJobId;
  String? agentPlanId;
  String? agentError;
  final List<Map<String, dynamic>> agentEvents = [];

  List<Map<String, dynamic>> pendingApprovals = [];
  bool approvalsLoading = false;
  String? approvalActionBusy;

  String? _voiceApprovalPlanId;
  String? _voiceApprovalTaskId;
  String? _voiceApprovalChallenge;
  String? _voiceApprovalFingerprint;
  Timer? _voiceApprovalExpiryTimer;
  bool _voiceApprovalPromptBusy = false;

  List<Map<String, dynamic>> communicationApps = [];
  Map<String, dynamic> communicationDiscovery = {};
  bool communicationLoading = false;
  String? communicationError;

  List<Map<String, dynamic>> reports = [];
  bool reportsLoading = false;
  String? reportsError;

  final List<IconData> icons = [
    Icons.dashboard_rounded,
    Icons.forum_rounded,
    Icons.psychology_rounded,
    Icons.description_rounded,
    Icons.memory_rounded,
    Icons.handyman_rounded,
    Icons.settings_rounded,
    Icons.forum_outlined,
  ];

  final List<String> sections = [
    'Overview',
    'Conversations',
    'Agent Activity',
    'Reports',
    'Memory',
    'Tools',
    'Settings',
    'Communication',
  ];

  @override
  void initState() {
    super.initState();
    _initializeConnection();
    _initializeVoice();
    _initializeHeyRahlBridge();
    _refreshAndroidAccessibility();
  }

  Future<void> _initializeConnection() async {
    try {
      final preferences = await SharedPreferences.getInstance();
      sessionId = preferences.getString('rahl_session_id');
      apiBaseUrl = preferences.getString('rahl_server_url') ?? apiBaseUrl;
      apiToken = await secureStorage.read(key: 'rahl_api_token') ?? '';
    } catch (_) {
      // A new session can still be created if storage is unavailable.
    }

    serverUrlController.text = apiBaseUrl;
    await checkBackend();

    if (backendOnline) {
      await _loadProactiveData();
    }

    if (sessionId != null && backendOnline) {
      await _restoreConversationHistory();
    }
  }

  Future<void> _restoreConversationHistory() async {
    final savedSession = sessionId;

    if (savedSession == null || savedSession.isEmpty || !backendOnline) {
      return;
    }

    try {
      final uri = Uri.parse('$apiBaseUrl/api/chat/history')
          .replace(queryParameters: {'session_id': savedSession});

      final request = await httpClient
          .getUrl(uri)
          .timeout(const Duration(seconds: 15));

      _applyApiAuthentication(request);

      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );

      final responseText = await response.transform(utf8.decoder).join();

      if (response.statusCode != 200) {
        debugPrint(
          'RAHL conversation restoration returned HTTP '
          '${response.statusCode}.',
        );
        return;
      }

      final body = jsonDecode(responseText);

      if (body is! Map || body['messages'] is! List) {
        debugPrint('RAHL returned invalid conversation history.');
        return;
      }

      final restored = <RahlChatMessage>[];

      for (final item in body['messages']) {
        if (item is! Map) continue;

        final role = item['role']?.toString();
        final content = item['content']?.toString() ?? '';

        if (content.trim().isEmpty) continue;

        if (role != 'user' && role != 'assistant') {
          continue;
        }

        restored.add(RahlChatMessage(content, fromUser: role == 'user'));
      }

      if (!mounted || sessionId != savedSession) {
        return;
      }

      setState(() {
        messages
          ..clear()
          ..addAll(restored);
      });

      debugPrint('RAHL restored ${restored.length} conversation messages.');
    } catch (error) {
      debugPrint('RAHL conversation restoration failed: $error');
    }
  }

  @override
  void dispose() {
    _voiceApprovalExpiryTimer?.cancel();
    _voiceApprovalExpiryTimer = null;
    _voiceApprovalChallenge = null;
    _voiceApprovalTaskId = null;
    _voiceApprovalPlanId = null;
    _voiceApprovalFingerprint = null;
    speech.stop();
    voice.stop();
    heyRahlSubscription?.cancel();
    if (heyRahlActive) {
      heyRahlChannel.invokeMethod<void>('stop').catchError((_) {});
    }
    messageController.dispose();
    objectiveController.dispose();
    serverUrlController.dispose();
    apiTokenController.dispose();
    androidTextController.dispose();
    androidSemanticQueryController.dispose();
    httpClient.close(force: true);
    super.dispose();
  }

  void _applyApiAuthentication(HttpClientRequest request) {
    if (apiToken.isNotEmpty) {
      request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $apiToken');
    }
  }

  Future<void> saveConnectionSettings() async {
    final rawUrl = serverUrlController.text.trim();
    final parsed = Uri.tryParse(rawUrl);
    final token = apiTokenController.text.trim();

    if (parsed == null ||
        !parsed.hasAuthority ||
        !{'http', 'https'}.contains(parsed.scheme) ||
        parsed.query.isNotEmpty ||
        parsed.fragment.isNotEmpty) {
      setState(
        () => connectionMessage = 'Enter a valid HTTP or HTTPS server address.',
      );
      return;
    }

    final localHost =
        parsed.host == 'localhost' ||
        parsed.host == '127.0.0.1' ||
        parsed.host == '10.0.2.2';
    if (parsed.scheme != 'https' && !localHost) {
      setState(() => connectionMessage = 'Use HTTPS for remote servers.');
      return;
    }

    if (token.isEmpty) {
      setState(() => connectionMessage = 'Enter the server access token.');
      return;
    }

    setState(() {
      connectionSaving = true;
      connectionMessage = 'Saving connection settings...';
    });

    try {
      final normalizedUrl = rawUrl.replaceFirst(RegExp(r'/+$'), '');
      final preferences = await SharedPreferences.getInstance();
      await preferences.setString('rahl_server_url', normalizedUrl);
      await secureStorage.write(key: 'rahl_api_token', value: token);

      apiBaseUrl = normalizedUrl;
      apiToken = token;
      apiTokenController.clear();

      if (mounted) {
        setState(
          () =>
              connectionMessage = 'Settings saved. Testing RAHL connection...',
        );
      }
      await checkBackend();
      if (mounted) {
        setState(() {
          connectionMessage = backendOnline
              ? 'Secure connection to RAHL established.'
              : 'Settings saved, but the server did not authenticate or respond.';
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => connectionMessage = 'Could not save settings: $e');
      }
    } finally {
      if (mounted) setState(() => connectionSaving = false);
    }
  }

  Future<void> checkBackend() async {
    try {
      final request = await httpClient
          .getUrl(Uri.parse('$apiBaseUrl/api/health'))
          .timeout(const Duration(seconds: 15));

      _applyApiAuthentication(request);
      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );

      final body = jsonDecode(await response.transform(utf8.decoder).join());

      final online =
          response.statusCode == 200 &&
          body is Map &&
          body['api'] == 'online' &&
          body['backend']?['status'] == 'online';

      if (!mounted) return;

      setState(() {
        backendOnline = online;
        backendStatus = online
            ? 'RAHL engine connected'
            : 'RAHL engine unavailable';
      });
    } catch (_) {
      if (!mounted) return;

      setState(() {
        backendOnline = false;
        backendStatus = 'Backend not connected';
      });
    }
  }

  void _initializeHeyRahlBridge() {
    heyRahlSubscription = heyRahlEventChannel.receiveBroadcastStream().listen(
      _handleHeyRahlEvent,
      onError: (Object error) {
        if (!mounted) return;
        setState(() {
          voiceStatus = 'Hey RAHL connection error: $error';
        });
      },
    );
  }

  Future<void> _handleVoiceInput(String input) async {
    final spoken = input.trim();

    if (spoken.isEmpty || !mounted) return;

    // An outstanding approval always takes priority.
    if (agentStatus == 'awaiting_approval') {
      await _handleVoiceApprovalCommand(spoken);
      return;
    }

    final command = spoken
        .toLowerCase()
        .replaceAll(RegExp(r'\\s+'), ' ')
        .trim();

    if (command == 'stop dictation' ||
        command == 'end dictation' ||
        command == 'finish dictation') {
      if (androidVoiceDictationActive) {
        await _stopAndroidVoiceDictation();
      } else {
        await _speak('Dictation is not active.');
      }
      return;
    }

    if (command == 'start dictation' ||
        command == 'begin dictation' ||
        command == 'rahl start dictation') {
      await _startAndroidVoiceDictation();
      return;
    }

    final typeMatch = RegExp(
      r'^(?:please )?(?:type|enter|write) (?:this )?(.+)$',
      caseSensitive: false,
    ).firstMatch(spoken);

    if (typeMatch != null) {
      await _typeVoiceText(typeMatch.group(1)!.trim());
      return;
    }

    // Only explicit task prefixes can start autonomous execution.
    final taskPrefix = RegExp(
      r'^(?:execute task|run objective|start task|perform task|rahl,\s*execute|rahl execute)\s*:\s*',
      caseSensitive: false,
    );

    final match = taskPrefix.firstMatch(spoken);

    if (match != null) {
      final objective = spoken.substring(match.end).trim();

      if (objective.isEmpty) {
        await _speak('Please tell me what task you want me to execute.');
        return;
      }

      setState(() {
        objectiveController.text = objective;
        voiceStatus = 'Explicit task request received. Preparing RAHL...';
        voiceAgentRun = true;
      });

      if (!backendOnline) {
        voiceAgentRun = false;

        setState(() {
          voiceStatus = 'Task captured, but RAHL backend is offline';
        });

        await _speak('I heard your task, but the RAHL engine is offline.');
        return;
      }

      await _speak('I heard your task. Preparing the autonomous agent.');

      if (mounted) {
        await startAgentRun();
      }

      return;
    }

    // Normal speech is conversation, never an implicit autonomous action.
    setState(() {
      voiceStatus = 'RAHL is considering your message...';
    });

    await _sendConversationMessage(spoken, speakResponse: true);
  }

  Future<void> _handleHeyRahlEvent(dynamic event) async {
    if (!mounted || event is! Map) return;

    final type = event['type']?.toString() ?? '';
    final value = event['value']?.toString() ?? '';

    if (type == 'stopped') {
      _invalidateVoiceApprovalPrompt();

      setState(() {
        heyRahlActive = false;
        heyRahlStarting = false;
        voiceStatus = value.isEmpty ? 'Hey RAHL stopped' : value;
      });

      return;
    }

    if (type == 'error') {
      _invalidateVoiceApprovalPrompt();

      setState(() {
        heyRahlStarting = false;
        heyRahlActive = false;
        voiceStatus = 'Hey RAHL error: $value';
      });

      return;
    }

    if (type == 'status' || type == 'wake') {
      setState(() {
        voiceStatus = value.isEmpty
            ? (type == 'wake' ? 'Wake phrase detected' : 'Hey RAHL active')
            : value;
      });

      return;
    }

    if (type == 'command') {
      await _handleVoiceInput(value);
    }
  }

  Future<void> _startHeyRahl() async {
    if (heyRahlActive || heyRahlStarting) return;

    if (listeningForCommand || speech.isListening) {
      await speech.stop();
      if (mounted) {
        setState(() => listeningForCommand = false);
      }
    }

    final permission = await Permission.microphone.request();

    if (!permission.isGranted) {
      if (mounted) {
        setState(() => voiceStatus = 'Microphone permission denied');
      }
      return;
    }

    // Android 13+ notification permission is requested separately.
    // Denial does not automatically prevent microphone foreground-service
    // operation, but Android may limit notification visibility.
    var notificationPermissionGranted = true;

    try {
      final notificationPermission = await Permission.notification.request();

      notificationPermissionGranted = notificationPermission.isGranted;
    } catch (_) {
      // Older Android versions or unsupported permission implementations
      // should not prevent the voice service from starting.
    }

    if (!mounted) return;

    setState(() {
      heyRahlStarting = true;
      voiceStatus = 'Starting Hey RAHL...';
    });

    try {
      final supported =
          await heyRahlChannel.invokeMethod<bool>('isSupported') ?? false;

      if (!supported) {
        throw Exception('Android speech recognition is unavailable');
      }

      await heyRahlChannel.invokeMethod<void>('start');

      if (!mounted) return;

      setState(() {
        heyRahlActive = true;
        heyRahlStarting = false;
        voiceStatus = notificationPermissionGranted
            ? 'Hey RAHL service started'
            : 'Hey RAHL started. Notifications are not permitted.';
      });
    } catch (error) {
      if (!mounted) return;

      setState(() {
        heyRahlActive = false;
        heyRahlStarting = false;
        voiceStatus = 'Could not start Hey RAHL: $error';
      });
    }
  }

  Future<void> _stopHeyRahl() async {
    _invalidateVoiceApprovalPrompt();
    try {
      await heyRahlChannel.invokeMethod<void>('stop');
    } catch (error) {
      if (mounted) {
        setState(() => voiceStatus = 'Could not stop Hey RAHL: $error');
      }
      return;
    }

    if (!mounted) return;

    setState(() {
      heyRahlActive = false;
      heyRahlStarting = false;
      voiceStatus = 'Hey RAHL stopped';
    });
  }

  Future<void> _initializeVoice() async {
    try {
      await voice.setLanguage('en-US');
      await voice.setSpeechRate(0.48);
      await voice.awaitSpeakCompletion(true);
      voiceAvailable = await speech.initialize(
        onStatus: (status) {
          if (!mounted) return;
          if (status == 'notListening' && androidVoiceDictationActive) {
            _scheduleDictationRestart();
          } else if (status == 'notListening' && listeningForCommand) {
            setState(() => listeningForCommand = false);
          }
        },
        onError: (error) {
          if (!mounted) return;
          setState(() {
            listeningForCommand = false;
            voiceStatus = 'Voice error: ${error.errorMsg}';
          });
        },
      );
      if (mounted) {
        setState(
          () => voiceStatus = voiceAvailable
              ? 'Voice ready'
              : 'Speech recognition unavailable',
        );
      }
    } catch (e) {
      if (mounted) setState(() => voiceStatus = 'Voice setup failed: $e');
    }
  }

  Future<void> _speak(String text) {
    final message = text.trim();
    if (message.isEmpty) return Future<void>.value();

    final generation = _speechGeneration;

    final task = _speechQueue.then((_) async {
      if (!mounted || generation != _speechGeneration) return;
      var nativePaused = false;

      try {
        if (heyRahlActive) {
          try {
            await heyRahlChannel.invokeMethod<void>('pauseListening');
            nativePaused = true;
          } catch (_) {
            // TTS can still proceed if the native pause bridge fails.
          }
        }

        if (generation != _speechGeneration || !mounted) return;

        await voice.speak(message);
      } catch (error) {
        if (mounted) {
          setState(() => voiceStatus = 'Speech output failed: $error');
        }
      } finally {
        if (nativePaused && heyRahlActive && mounted) {
          try {
            await heyRahlChannel.invokeMethod<void>('resumeListening');
          } catch (_) {}
        }
      }
    });

    _speechQueue = task.catchError((_) {});
    return task;
  }

  Future<void> _stopSpeaking() async {
    // Invalidate queued announcements as well as the current utterance.
    _speechGeneration++;

    try {
      await voice.stop();
    } catch (_) {}

    if (heyRahlActive && mounted) {
      try {
        await heyRahlChannel.invokeMethod<void>('resumeListening');
      } catch (_) {}
    }
    if (mounted) {
      setState(() => voiceStatus = 'Speech stopped');
    }
  }

  String _joinDictation(String left, String right) {
    final a = left;
    final b = right.trim();
    if (b.isEmpty) return a;
    if (a.isEmpty || RegExp(r'\s$').hasMatch(a)) return '$a$b';
    return '$a $b';
  }

  Future<void> _typeVoiceText(String text) async {
    if (text.isEmpty || !mounted) return;
    try {
      final focused = await androidChannel.invokeMapMethod<String, dynamic>(
        'getFocusedText',
      );
      if (focused?['success'] != true) {
        setState(
          () => voiceStatus =
              'Voice typing unavailable: no verified focused text field.',
        );
        return;
      }

      final current = (focused?['text'] ?? '').toString();
      final combined = _joinDictation(current, text);
      if (combined.length > 4000) {
        setState(
          () => voiceStatus = 'Voice typing stopped: text limit reached.',
        );
        return;
      }

      final result = await androidChannel.invokeMapMethod<String, dynamic>(
        'typeText',
        <String, dynamic>{'text': combined},
      );
      if (!mounted) return;

      final verified =
          result?['success'] == true && result?['verified'] == true;
      setState(
        () => voiceStatus = verified
            ? 'Voice text entered and verified.'
            : 'Voice typing not verified: ${result?['reason'] ?? 'unknown error'}',
      );
    } catch (error) {
      if (mounted) {
        setState(() => voiceStatus = 'Voice typing failed: $error');
      }
    }
  }

  Future<void> _startAndroidVoiceDictation() async {
    if (androidVoiceDictationActive ||
        listeningForCommand ||
        agentRunning ||
        agentStarting)
      return;

    if (!androidAccessibilityConnected) {
      setState(
        () => voiceStatus =
            'Enable and connect Android accessibility before dictation.',
      );
      return;
    }

    final permission = await Permission.microphone.request();
    if (!permission.isGranted) {
      if (mounted)
        setState(() => voiceStatus = 'Microphone permission denied.');
      return;
    }

    if (!voiceAvailable) await _initializeVoice();
    if (!voiceAvailable || !mounted) return;

    try {
      final focused = await androidChannel.invokeMapMethod<String, dynamic>(
        'getFocusedText',
      );
      if (focused?['success'] != true) {
        setState(
          () => voiceStatus =
              'Focus a supported text field before starting dictation.',
        );
        return;
      }

      _dictationBaseline = (focused?['text'] ?? '').toString();
      _dictationPackage = (focused?['package'] ?? '').toString();
      _dictationCommitted = '';
      _dictationInterim = '';

      _dictationResumeHeyRahl = heyRahlActive;
      if (_dictationResumeHeyRahl) {
        await heyRahlChannel.invokeMethod<void>('pauseListening');
      }

      setState(() {
        androidVoiceDictationActive = true;
        listeningForCommand = true;
        voiceStatus = 'Dictation active. Speak into the focused field.';
      });

      await _listenForAndroidDictation();
    } catch (error) {
      if (mounted) {
        setState(() {
          androidVoiceDictationActive = false;
          listeningForCommand = false;
          voiceStatus = 'Could not start dictation: $error';
        });
      }
    }
  }

  Future<void> _listenForAndroidDictation() async {
    if (!androidVoiceDictationActive || !mounted) return;
    try {
      await speech.listen(
        listenOptions: SpeechListenOptions(
          partialResults: true,
          listenFor: const Duration(minutes: 5),
          pauseFor: const Duration(seconds: 5),
        ),
        onResult: (result) {
          if (!androidVoiceDictationActive || !mounted) return;
          final words = result.recognizedWords.trim();
          if (words.isEmpty) return;

          if (result.finalResult &&
              RegExp(
                r'^(stop|end|finish) dictation[.! ]*$',
                caseSensitive: false,
              ).hasMatch(words)) {
            _stopAndroidVoiceDictation();
            return;
          }

          if (result.finalResult) {
            _dictationCommitted = _joinDictation(_dictationCommitted, words);
            _dictationInterim = '';
          } else {
            _dictationInterim = words;
          }
          _queueDictationUpdate();
        },
      );
    } catch (error) {
      if (mounted) {
        setState(() => voiceStatus = 'Dictation recognition failed: $error');
      }
      await _stopAndroidVoiceDictation();
    }
  }

  void _queueDictationUpdate() {
    final target = _joinDictation(
      _joinDictation(_dictationBaseline, _dictationCommitted),
      _dictationInterim,
    );

    if (target.length > 4000) {
      _stopAndroidVoiceDictation();
      if (mounted) {
        setState(() => voiceStatus = 'Dictation stopped: text limit reached.');
      }
      return;
    }

    _dictationQueue = _dictationQueue
        .then((_) async {
          if (!androidVoiceDictationActive || !mounted) return;

          try {
            final focused = await androidChannel
                .invokeMapMethod<String, dynamic>('getFocusedText');
            if (focused?['success'] != true ||
                (focused?['package'] ?? '').toString() != _dictationPackage) {
              await _stopAndroidVoiceDictation();
              if (mounted) {
                setState(
                  () => voiceStatus =
                      'Dictation stopped: the focused app or field changed.',
                );
              }
              return;
            }

            final result = await androidChannel
                .invokeMapMethod<String, dynamic>('typeText', <String, dynamic>{
                  'text': target,
                });

            if (result?['success'] != true || result?['verified'] != true) {
              await _stopAndroidVoiceDictation();
              if (mounted) {
                setState(
                  () => voiceStatus =
                      'Dictation stopped: Android could not verify the text.',
                );
              }
            }
          } catch (error) {
            await _stopAndroidVoiceDictation();
            if (mounted) {
              setState(() => voiceStatus = 'Dictation failed: $error');
            }
          }
        })
        .catchError((_) {});
  }

  void _scheduleDictationRestart() {
    if (_dictationRestartPending || !androidVoiceDictationActive) return;
    _dictationRestartPending = true;
    Future.delayed(const Duration(milliseconds: 350), () async {
      _dictationRestartPending = false;
      if (!androidVoiceDictationActive || !mounted) return;
      await _listenForAndroidDictation();
    });
  }

  Future<void> _stopAndroidVoiceDictation() async {
    if (!androidVoiceDictationActive && !_dictationResumeHeyRahl) return;

    androidVoiceDictationActive = false;
    _dictationRestartPending = false;
    try {
      await speech.stop();
      await _dictationQueue;
    } catch (_) {}

    final resumeHeyRahl = _dictationResumeHeyRahl;
    _dictationResumeHeyRahl = false;

    if (resumeHeyRahl && heyRahlActive && mounted) {
      try {
        await heyRahlChannel.invokeMethod<void>('resumeListening');
      } catch (_) {}
    }

    if (mounted) {
      setState(() {
        listeningForCommand = false;
        voiceStatus = 'Dictation stopped.';
      });
    }
  }

  Future<void> _startVoiceCommand() async {
    if (heyRahlActive || heyRahlStarting) {
      if (mounted) {
        setState(() {
          voiceStatus =
              'Hey RAHL is active. Say Hey RAHL followed by your message.';
        });
      }

      return;
    }

    if (listeningForCommand || agentRunning || agentStarting) return;

    final permission = await Permission.microphone.request();

    if (!permission.isGranted) {
      if (mounted) {
        setState(() {
          voiceStatus = 'Microphone permission denied';
        });
      }

      return;
    }

    if (!voiceAvailable) {
      await _initializeVoice();
    }

    if (!voiceAvailable || !mounted) return;

    setState(() {
      listeningForCommand = true;
      voiceStatus = 'Listening...';
    });

    await speech.listen(
      listenOptions: SpeechListenOptions(
        listenFor: const Duration(seconds: 30),
        pauseFor: const Duration(seconds: 4),
      ),
      onResult: (result) async {
        if (!result.finalResult || !mounted) return;

        final spoken = result.recognizedWords.trim();

        await speech.stop();

        if (!mounted) return;

        setState(() {
          listeningForCommand = false;
          voiceStatus = spoken.isEmpty
              ? 'No speech detected. Try again.'
              : 'Voice message received.';
        });

        if (spoken.isNotEmpty) {
          await _handleVoiceInput(spoken);
        }
      },
    );
  }

  Future<void> _announceVoiceCompletion(String status) async {
    if (!voiceAgentRun) return;
    voiceAgentRun = false;
    if (status == 'completed') {
      await _speak(
        'Your objective has completed. Check RAHL Agent Activity for results.',
      );
    } else {
      await _speak(
        'Your objective ended with status $status. Check Agent Activity for details.',
      );
    }
    if (mounted) {
      setState(() => voiceStatus = 'Voice objective finished: $status');
    }
  }

  Future<void> sendMessage() async {
    final text = messageController.text.trim();

    if (text.isEmpty || sending) return;

    messageController.clear();

    await _sendConversationMessage(text);
  }

  Future<void> _sendConversationMessage(
    String text, {
    bool speakResponse = false,
  }) async {
    final message = text.trim();

    if (message.isEmpty || sending || !mounted) return;

    setState(() {
      messages.add(RahlChatMessage(message, fromUser: true));
      sending = true;
      selected = 1;
    });

    try {
      final request = await httpClient
          .postUrl(Uri.parse('$apiBaseUrl/api/chat'))
          .timeout(const Duration(seconds: 20));

      _applyApiAuthentication(request);
      request.headers.contentType = ContentType.json;

      request.write(jsonEncode({'message': message, 'session_id': sessionId}));

      final response = await request.close().timeout(
        const Duration(minutes: 5),
      );

      final responseText = await response.transform(utf8.decoder).join();
      final body = jsonDecode(responseText);

      if (response.statusCode != 200) {
        final detail = body is Map ? body['detail']?.toString() : null;

        throw Exception(detail ?? 'RAHL returned HTTP ${response.statusCode}');
      }

      if (body is! Map ||
          body['response'] is! String ||
          (body['response'] as String).trim().isEmpty) {
        throw Exception('RAHL returned an invalid response.');
      }

      final returnedSession = body['session_id'];

      if (returnedSession != null) {
        sessionId = returnedSession.toString();

        try {
          final preferences = await SharedPreferences.getInstance();

          await preferences.setString('rahl_session_id', sessionId!);
        } catch (_) {
          // Conversation remains usable if persistence fails.
        }
      }

      if (!mounted) return;

      final answer = body['response'].toString();

      setState(() {
        messages.add(RahlChatMessage(answer, fromUser: false));

        backendOnline = true;
        backendStatus = 'RAHL engine connected';
        voiceStatus = 'Conversation response received.';
      });

      if (speakResponse && mounted) {
        await _speak(answer);
      }
    } catch (error) {
      if (!mounted) return;

      setState(() {
        messages.add(
          RahlChatMessage('Connection error: $error', fromUser: false),
        );

        backendStatus = 'Connection error';
        voiceStatus = 'Could not complete the conversation request.';
      });
    } finally {
      if (mounted) {
        setState(() {
          sending = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Row(
          children: [
            NavigationRail(
              backgroundColor: const Color(0xFF0B1220),
              extended: MediaQuery.of(context).size.width > 900,
              minWidth: 76,
              minExtendedWidth: 220,
              selectedIndex: selected,
              onDestinationSelected: (index) {
                setState(() => selected = index);
                if (index == 3) loadReports();
                if (index == 7) loadCommunicationCapabilities();
              },
              leading: Padding(
                padding: const EdgeInsets.symmetric(vertical: 28),
                child: Column(
                  children: [
                    Container(
                      width: 46,
                      height: 46,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(15),
                        border: Border.all(color: accent, width: 1.5),
                        color: accent.withValues(alpha: 0.10),
                      ),
                      child: const Icon(
                        Icons.all_inclusive_rounded,
                        color: accent,
                        size: 30,
                      ),
                    ),
                    const SizedBox(height: 12),
                    if (MediaQuery.of(context).size.width > 900)
                      const Text(
                        'RAHL',
                        style: TextStyle(
                          fontSize: 19,
                          fontWeight: FontWeight.bold,
                          letterSpacing: 4,
                        ),
                      ),
                  ],
                ),
              ),
              destinations: List.generate(
                sections.length,
                (i) => NavigationRailDestination(
                  icon: Icon(icons[i]),
                  label: Text(sections[i]),
                ),
              ),
              trailing: const Expanded(
                child: Align(
                  alignment: Alignment.bottomCenter,
                  child: Padding(
                    padding: EdgeInsets.only(bottom: 22),
                    child: Icon(Icons.shield_outlined, color: muted),
                  ),
                ),
              ),
            ),
            const VerticalDivider(width: 1, color: Color(0xFF202B3D)),
            Expanded(
              child: Column(
                children: [
                  _topBar(),
                  Expanded(
                    child: selected == 1
                        ? _chatPage()
                        : selected == 0
                        ? _overview()
                        : selected == 2
                        ? _agentActivityPage()
                        : selected == 3
                        ? _reportsPage()
                        : selected == 6
                        ? _settingsPage()
                        : selected == 7
                        ? _communicationPage()
                        : _placeholderPage(),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _topBar() {
    return Container(
      height: 76,
      padding: const EdgeInsets.symmetric(horizontal: 28),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: Color(0xFF202B3D))),
      ),
      child: Row(
        children: [
          Text(
            sections[selected],
            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600),
          ),
          const Spacer(),
          Icon(
            Icons.circle,
            size: 9,
            color: backendOnline ? Colors.greenAccent : Colors.orangeAccent,
          ),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              backendStatus,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: muted, fontSize: 12),
            ),
          ),
          const SizedBox(width: 20),
          const CircleAvatar(
            radius: 17,
            backgroundColor: Color(0xFF18364A),
            child: Icon(Icons.person_outline, color: accent, size: 20),
          ),
        ],
      ),
    );
  }

  Widget _overview() {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(32),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'POWER THROUGH KNOWLEDGE.',
            style: TextStyle(
              color: accent,
              letterSpacing: 3,
              fontSize: 11,
              fontWeight: FontWeight.bold,
            ),
          ),
          const SizedBox(height: 12),
          const Text(
            'Welcome to RAHL.',
            style: TextStyle(fontSize: 34, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 10),
          const Text(
            'Your intelligent assistant. One unified experience.',
            style: TextStyle(color: muted, fontSize: 15),
          ),
          const SizedBox(height: 30),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(26),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(20),
              gradient: const LinearGradient(
                colors: [Color(0xFF142C46), Color(0xFF101827)],
              ),
              border: Border.all(color: const Color(0xFF24445D)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(
                  Icons.all_inclusive_rounded,
                  color: accent,
                  size: 42,
                ),
                const SizedBox(height: 18),
                const Text(
                  'RAHL UNIVERSAL',
                  style: TextStyle(
                    fontSize: 23,
                    fontWeight: FontWeight.bold,
                    letterSpacing: 2,
                  ),
                ),
                const SizedBox(height: 8),
                const Text(
                  'Observe. Understand. Plan. Act. Verify. Learn.',
                  style: TextStyle(color: muted),
                ),
                const SizedBox(height: 22),
                FilledButton.icon(
                  onPressed: () => setState(() => selected = 1),
                  icon: const Icon(Icons.chat_bubble_outline),
                  label: const Text('Start a conversation'),
                ),
              ],
            ),
          ),
          const SizedBox(height: 28),
          const Text(
            'SYSTEM MODULES',
            style: TextStyle(
              color: muted,
              letterSpacing: 2,
              fontSize: 12,
              fontWeight: FontWeight.bold,
            ),
          ),
          const SizedBox(height: 16),
          LayoutBuilder(
            builder: (context, constraints) {
              final columns = constraints.maxWidth > 850 ? 3 : 2;
              final modules = [
                ('Intelligence', Icons.psychology, 'Gemini primary'),
                ('Fallback', Icons.memory, 'Ollama secondary'),
                ('Agent', Icons.smart_toy, 'Runtime integration pending'),
                ('Memory', Icons.storage, 'Connection pending'),
                ('Tools', Icons.build_circle, 'Permission controlled'),
                ('Connectivity', Icons.cloud_outlined, 'Backend not connected'),
              ];

              return GridView.builder(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                itemCount: modules.length,
                gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                  crossAxisCount: columns,
                  crossAxisSpacing: 14,
                  mainAxisSpacing: 14,
                  childAspectRatio: 2.5,
                ),
                itemBuilder: (context, index) {
                  final item = modules[index];
                  return Container(
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: panel,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: const Color(0xFF243149)),
                    ),
                    child: Row(
                      children: [
                        Icon(item.$2, color: accent, size: 25),
                        const SizedBox(width: 13),
                        Expanded(
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                item.$1,
                                style: const TextStyle(
                                  fontWeight: FontWeight.bold,
                                ),
                              ),
                              const SizedBox(height: 5),
                              Text(
                                item.$3,
                                style: const TextStyle(
                                  color: muted,
                                  fontSize: 11,
                                ),
                                overflow: TextOverflow.ellipsis,
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  );
                },
              );
            },
          ),
          const SizedBox(height: 30),
          const Center(
            child: Text(
              'POWER THROUGH KNOWLEDGE. CONTROL THROUGH CODE.',
              textAlign: TextAlign.center,
              style: TextStyle(
                color: Color(0xFF52627B),
                fontSize: 10,
                letterSpacing: 2,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _chatPage() {
    return Column(
      children: [
        Expanded(
          child: messages.isEmpty
              ? Center(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const Icon(
                        Icons.all_inclusive_rounded,
                        color: accent,
                        size: 65,
                      ),
                      const SizedBox(height: 18),
                      const Text(
                        'Talk to RAHL',
                        style: TextStyle(
                          fontSize: 27,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        'Your RAHL intelligence is ready.',
                        style: TextStyle(color: muted),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        backendStatus,
                        style: TextStyle(
                          color: backendOnline
                              ? Colors.greenAccent
                              : Colors.orangeAccent,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                )
              : ListView.builder(
                  padding: const EdgeInsets.all(24),
                  itemCount: messages.length + (sending ? 1 : 0),
                  itemBuilder: (context, index) {
                    if (sending && index == messages.length) {
                      return const Align(
                        alignment: Alignment.centerLeft,
                        child: Padding(
                          padding: EdgeInsets.all(16),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              SizedBox(
                                width: 17,
                                height: 17,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: accent,
                                ),
                              ),
                              SizedBox(width: 12),
                              Text(
                                'RAHL is thinking...',
                                style: TextStyle(color: muted),
                              ),
                            ],
                          ),
                        ),
                      );
                    }

                    final message = messages[index];

                    return Align(
                      alignment: message.fromUser
                          ? Alignment.centerRight
                          : Alignment.centerLeft,
                      child: Container(
                        margin: const EdgeInsets.only(bottom: 12),
                        padding: const EdgeInsets.all(16),
                        constraints: const BoxConstraints(maxWidth: 600),
                        decoration: BoxDecoration(
                          color: message.fromUser
                              ? const Color(0xFF18364A)
                              : panel,
                          borderRadius: BorderRadius.circular(15),
                          border: Border.all(
                            color: message.fromUser
                                ? const Color(0xFF24536B)
                                : const Color(0xFF243149),
                          ),
                        ),
                        child: SelectableText(message.text),
                      ),
                    );
                  },
                ),
        ),
        Container(
          padding: const EdgeInsets.all(20),
          decoration: const BoxDecoration(
            border: Border(top: BorderSide(color: Color(0xFF202B3D))),
          ),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: messageController,
                  enabled: !sending,
                  onSubmitted: (_) => sendMessage(),
                  decoration: InputDecoration(
                    hintText: 'Message RAHL...',
                    filled: true,
                    fillColor: panel,
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(15),
                      borderSide: BorderSide.none,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton(
                tooltip: 'Speak to RAHL',
                onPressed:
                    (listeningForCommand || heyRahlActive || heyRahlStarting)
                    ? null
                    : _startVoiceCommand,
                icon: Icon(
                  listeningForCommand ? Icons.mic : Icons.mic_none_rounded,
                  color: listeningForCommand ? Colors.greenAccent : accent,
                ),
              ),
              IconButton(
                tooltip: 'Stop speaking',
                onPressed: _stopSpeaking,
                icon: const Icon(
                  Icons.stop_circle_outlined,
                  color: Colors.orangeAccent,
                ),
              ),
              IconButton(
                tooltip: heyRahlActive ? 'Stop Hey RAHL' : 'Start Hey RAHL',
                onPressed: heyRahlStarting
                    ? null
                    : (heyRahlActive ? _stopHeyRahl : _startHeyRahl),
                icon: heyRahlStarting
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : Icon(
                        heyRahlActive
                            ? Icons.hearing_rounded
                            : Icons.record_voice_over_rounded,
                        color: heyRahlActive ? Colors.greenAccent : accent,
                      ),
              ),
              const SizedBox(width: 4),
              IconButton.filled(
                onPressed: sending ? null : sendMessage,
                icon: const Icon(Icons.arrow_upward_rounded),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Future<void> _announceAgentProgress(dynamic rawEvents) async {
    if (!(voiceAgentRun || heyRahlActive) || rawEvents is! List) return;

    final events = rawEvents
        .whereType<Map>()
        .map((event) => Map<String, dynamic>.from(event))
        .toList();

    events.sort((a, b) {
      final left = int.tryParse('${a['job_event_id'] ?? 0}') ?? 0;
      final right = int.tryParse('${b['job_event_id'] ?? 0}') ?? 0;
      return left.compareTo(right);
    });

    for (final event in events) {
      final eventId = int.tryParse('${event['job_event_id'] ?? 0}') ?? 0;

      if (eventId <= lastSpokenAgentEventId) continue;
      lastSpokenAgentEventId = eventId;

      final type = event['event_type']?.toString() ?? '';

      final announcement = switch (type) {
        'planning_started' =>
          "I'm analysing your objective and preparing a plan.",
        'planning_failed' =>
          'Planning encountered a problem. I will report the failure.',
        'plan_created' => 'The plan is ready. Execution can now proceed.',
        'task_started' => "I'm starting the next task.",
        'tool_execution_started' =>
          "I'm executing an approved or permitted tool action.",
        'tool_execution_completed' =>
          'The tool action has finished. I am checking its result.',
        'verification_started' => "I'm verifying the result.",
        'verification_passed' => 'The result passed verification.',
        'verification_failed' =>
          'Verification failed. The result needs attention.',
        // The action-specific approval prompt is announced after the
        // pending action has been fetched and checked.
        'approval_required' || 'awaiting_approval' => '',
        'approval_granted' =>
          'Your approval was received. The authorized action can proceed.',
        'action_rejected' =>
          'The proposed action was rejected. It will not be executed.',
        'resume_started' => "I'm resuming the saved execution.",
        'navigation_started' => "I'm starting adaptive app navigation.",
        'screen_observed' => "I've inspected the current app screen.",
        'navigation_action_selected' =>
          "I've selected the next navigation action.",
        'navigation_action_verified' => "The navigation action was verified.",
        'navigation_completed' => "I've completed the navigation task.",
        'navigation_paused' => "Navigation is paused.",
        'manual_required' => "I need your help to continue navigation.",
        'verification_retry_started' => "I'm retrying verification without repeating the completed tool action.",
        'reporting_started' =>
          'The execution phase has ended. I am preparing your report.',
        'reporting_completed' => 'Your report has been saved.',
        _ => '',
      };

      if (announcement.isNotEmpty) {
        await _speak(announcement);
      }

      if (!mounted) return;
    }
  }

  Future<void> startAgentRun() async {
    final objective = objectiveController.text.trim();
    if (objective.isEmpty || !backendOnline || agentStarting || agentRunning) {
      return;
    }

    lastSpokenAgentEventId = 0;
    _invalidateVoiceApprovalPrompt();

    setState(() {
      agentStarting = true;
      agentError = null;
      agentEvents.clear();
      pendingApprovals.clear();
      approvalsLoading = false;
      approvalActionBusy = null;
      agentJobId = null;
      agentPlanId = null;
      agentStatus = 'Submitting objective...';
    });

    try {
      final request = await httpClient.postUrl(
        Uri.parse('$apiBaseUrl/api/agent/runs'),
      );
      _applyApiAuthentication(request);
      request.headers.contentType = ContentType.json;
      request.write(
        jsonEncode({
          'objective': objective,
          'session_id': sessionId,
          'max_steps': 20,
          'max_tasks': 5,
        }),
      );

      final response = await request.close().timeout(
        const Duration(seconds: 30),
      );
      final body = jsonDecode(await response.transform(utf8.decoder).join());

      if (response.statusCode < 200 ||
          response.statusCode >= 300 ||
          body is! Map ||
          body['job_id'] == null) {
        throw Exception(
          body is Map
              ? (body['detail'] ?? body['message'] ?? 'Request failed')
              : 'Invalid response',
        );
      }

      if (!mounted) return;
      setState(() {
        agentJobId = body['job_id'].toString();
        agentStatus = (body['status'] ?? 'queued').toString();
        agentStarting = false;
        agentRunning = true;
      });

      pollAgentRun(agentJobId!);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        agentStarting = false;
        agentRunning = false;
        agentStatus = 'Failed to start';
        agentError = e.toString();
      });
    }
  }

  Future<void> pollAgentRun(String jobId) async {
    while (mounted && agentJobId == jobId && agentRunning) {
      try {
        final uri = Uri.parse(
          '$apiBaseUrl/api/agent/runs/$jobId?after_event_id=0',
        );
        final request = await httpClient.getUrl(uri);
        _applyApiAuthentication(request);
        final response = await request.close().timeout(
          const Duration(seconds: 20),
        );
        final body = jsonDecode(await response.transform(utf8.decoder).join());

        if (response.statusCode != 200 || body is! Map) {
          throw Exception(
            'Agent status request failed (${response.statusCode})',
          );
        }

        final events = body['events'];
        final status = (body['status'] ?? 'running').toString();
        final planId = body['plan_id']?.toString();

        if (!mounted || agentJobId != jobId) return;

        await _announceAgentProgress(events);

        setState(() {
          agentStatus = status;
          agentPlanId = planId ?? agentPlanId;
          if (events is List) {
            agentEvents
              ..clear()
              ..addAll(
                events.whereType<Map>().map(
                  (event) => Map<String, dynamic>.from(event),
                ),
              );
          }
          if (body['error'] != null) {
            agentError = body['error'].toString();
          }
        });

        if (status == 'awaiting_approval' && planId != null) {
          await _loadPendingApprovals(planId);
        } else if (_voiceApprovalChallenge != null) {
          _invalidateVoiceApprovalPrompt();
        }

        if ([
          'completed',
          'failed',
          'rejected',
          'cancelled',
          'needs_attention',
        ].contains(status)) {
          setState(() => agentRunning = false);

          // A completed run may have produced a report-backed
          // proactive suggestion. Refresh the existing Settings data.
          if (status == 'completed') {
            await _loadProactiveData();
          }

          await _announceVoiceCompletion(status);
          return;
        }
      } catch (e) {
        if (!mounted || agentJobId != jobId) return;
        setState(() => agentError = e.toString());
      }

      await Future.delayed(const Duration(seconds: 2));
    }
  }

  Future<void> _loadPendingApprovals(String planId) async {
    if (!mounted || agentPlanId != planId) return;

    if (mounted) {
      setState(() => approvalsLoading = true);
    }

    try {
      final request = await httpClient.getUrl(
        Uri.parse('$apiBaseUrl/api/agent/plans/$planId/approvals'),
      );
      _applyApiAuthentication(request);

      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );
      final raw = await response.transform(utf8.decoder).join();
      final body = jsonDecode(raw);

      if (response.statusCode != 200 || body is! Map) {
        throw Exception(
          'Pending approvals request failed (${response.statusCode})',
        );
      }

      final actions = body['pending_actions'];
      final parsed = actions is List
          ? actions
                .whereType<Map>()
                .map((item) => Map<String, dynamic>.from(item))
                .toList()
          : <Map<String, dynamic>>[];

      if (!mounted || agentPlanId != planId) return;

      setState(() {
        pendingApprovals = parsed;
        approvalsLoading = false;
      });

      await _armVoiceApprovalPrompt(parsed, planId);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        approvalsLoading = false;
        agentError = 'Could not load pending approvals: $e';
      });
    }
  }

  dynamic _canonicalApprovalValue(dynamic value) {
    if (value is Map) {
      final keys = value.keys.map((k) => k.toString()).toList()..sort();
      return <String, dynamic>{
        for (final key in keys) key: _canonicalApprovalValue(value[key]),
      };
    }
    if (value is List) {
      return value.map(_canonicalApprovalValue).toList();
    }
    return value;
  }

  String _approvalFingerprint(Map<String, dynamic> action) =>
      jsonEncode(_canonicalApprovalValue(action));

  String _newVoiceApprovalChallenge() {
    const words = [
      'amber',
      'cedar',
      'comet',
      'delta',
      'ember',
      'falcon',
      'garden',
      'harbor',
      'indigo',
      'jasmine',
      'kestrel',
      'lemon',
      'maple',
      'nectar',
      'ocean',
      'planet',
      'quartz',
      'river',
      'silver',
      'tango',
      'umber',
      'velvet',
      'willow',
      'xenon',
      'yellow',
      'zephyr',
      'acorn',
      'breeze',
      'copper',
      'dawn',
      'eagle',
      'forest',
    ];
    final random = math.Random.secure();
    return List.generate(
      4,
      (_) => words[random.nextInt(words.length)],
    ).join(' ');
  }

  String _voiceApprovalActionDescription(Map<String, dynamic> action) {
    final tool =
        (action['tool_name'] ??
                action['tool'] ??
                action['name'] ??
                'protected action')
            .toString();

    final args = action['arguments'] ?? action['args'];
    const safeKeys = {
      'operation',
      'path',
      'file_path',
      'destination',
      'target',
      'recipient',
      'package',
      'app',
      'subject',
      'url',
      'account',
    };

    final details = <String>[];
    if (args is Map) {
      for (final entry in args.entries) {
        final key = entry.key.toString().toLowerCase();
        if (!safeKeys.contains(key) ||
            RegExp(r'password|token|secret|credential|body|message|content|key')
                .hasMatch(key)) {
          continue;
        }

        final value = entry.value;
        if (value == null || value is Map || value is List) continue;

        var display = value.toString().replaceAll(RegExp(r'\s+'), ' ').trim();
        if (display.isEmpty) continue;
        if (display.length > 72) {
          display = '${display.substring(0, 69)}...';
        }

        details.add('$key $display');
        if (details.length == 3) break;
      }
    }

    return details.isEmpty
        ? 'the $tool action'
        : 'the $tool action involving ${details.join(', ')}';
  }

  void _invalidateVoiceApprovalPrompt() {
    _voiceApprovalExpiryTimer?.cancel();
    _voiceApprovalExpiryTimer = null;
    _voiceApprovalChallenge = null;
    _voiceApprovalTaskId = null;
    _voiceApprovalPlanId = null;
    _voiceApprovalFingerprint = null;
    _voiceApprovalPromptBusy = false;

    if (mounted) setState(() {});
  }

  Future<void> _armVoiceApprovalPrompt(
    List<Map<String, dynamic>> actions,
    String planId,
  ) async {
    if (!heyRahlActive || agentStatus != 'awaiting_approval') {
      if (_voiceApprovalChallenge != null) {
        _invalidateVoiceApprovalPrompt();
      }
      return;
    }

    Map<String, dynamic>? selectedAction;
    String taskId = '';

    for (final action in actions) {
      final id = (action['task_id'] ?? action['id'] ?? action['task'] ?? '')
          .toString();
      if (id.isNotEmpty) {
        selectedAction = action;
        taskId = id;
        break;
      }
    }

    if (selectedAction == null) {
      _invalidateVoiceApprovalPrompt();
      return;
    }

    final fingerprint = _approvalFingerprint(selectedAction);

    // Do not rotate or repeat a challenge on every two-second poll.
    if (_voiceApprovalPlanId == planId &&
        _voiceApprovalTaskId == taskId &&
        _voiceApprovalFingerprint == fingerprint &&
        _voiceApprovalChallenge != null) {
      return;
    }

    _invalidateVoiceApprovalPrompt();
    final challenge = _newVoiceApprovalChallenge();

    setState(() {
      _voiceApprovalPlanId = planId;
      _voiceApprovalTaskId = taskId;
      _voiceApprovalFingerprint = fingerprint;
      _voiceApprovalChallenge = challenge;
      _voiceApprovalPromptBusy = true;
    });

    final description = _voiceApprovalActionDescription(selectedAction);

    await _speak(
      'Human approval is required for $description. '
      'To approve this exact action, say Hey RAHL, then say approve $challenge. '
      'To reject it, say Hey RAHL, then say reject $challenge. '
      'The challenge expires shortly. Silence does not approve anything.',
    );

    if (!mounted ||
        _voiceApprovalChallenge != challenge ||
        _voiceApprovalTaskId != taskId ||
        _voiceApprovalPlanId != planId) {
      return;
    }

    setState(() => _voiceApprovalPromptBusy = false);

    _voiceApprovalExpiryTimer = Timer(const Duration(seconds: 45), () {
      if (!mounted || _voiceApprovalChallenge != challenge) return;

      _invalidateVoiceApprovalPrompt();
      setState(() {
        voiceStatus =
            'Approval challenge expired; manual decision remains available';
      });

      _speak(
        'The voice approval challenge expired. Nothing was approved. '
        'The action is still waiting for your decision in the approval panel.',
      );
    });
  }

  String _normalizeVoiceApprovalPhrase(String phrase) {
    return phrase
        .toLowerCase()
        .replaceAll(RegExp(r'[^a-z0-9\s]'), ' ')
        .replaceAll(RegExp(r'\s+'), ' ')
        .trim();
  }

  Future<void> _handleVoiceApprovalCommand(String phrase) async {
    final challenge = _voiceApprovalChallenge;
    final taskId = _voiceApprovalTaskId;
    final planId = _voiceApprovalPlanId;
    final fingerprint = _voiceApprovalFingerprint;
    final normalized = _normalizeVoiceApprovalPhrase(phrase);

    if ({
      'no',
      'cancel',
      'cancel approval',
      'stop approval',
    }.contains(normalized)) {
      _invalidateVoiceApprovalPrompt();
      await _speak(
        'The voice approval prompt is cancelled. '
        'The action has not been approved or rejected. '
        'You can still decide using the approval panel.',
      );
      return;
    }

    if (challenge == null ||
        taskId == null ||
        planId == null ||
        fingerprint == null) {
      await _speak(
        'There is no active voice approval challenge. Nothing was approved. '
        'Please use the approval panel.',
      );
      return;
    }

    final approvePhrase = 'approve ${_normalizeVoiceApprovalPhrase(challenge)}';
    final rejectPhrase = 'reject ${_normalizeVoiceApprovalPhrase(challenge)}';

    if (normalized != approvePhrase && normalized != rejectPhrase) {
      await _speak(
        'That does not match the action-specific approval phrase. '
        'Nothing was approved. Say approve $challenge, or reject $challenge.',
      );
      return;
    }

    if (_voiceApprovalPromptBusy || approvalActionBusy != null) {
      await _speak('The approval prompt is still being prepared. Please wait.');
      return;
    }

    final cachedActionExists = pendingApprovals.any((action) {
      return (action['task_id'] ?? action['id'] ?? action['task'] ?? '')
              .toString() ==
          taskId;
    });

    if (!heyRahlActive ||
        agentStatus != 'awaiting_approval' ||
        agentPlanId != planId ||
        !cachedActionExists) {
      _invalidateVoiceApprovalPrompt();
      await _speak(
        'The pending action has changed or is no longer available. '
        'Nothing was approved. Refreshing the approval list.',
      );
      if (agentPlanId != null) await _loadPendingApprovals(agentPlanId!);
      return;
    }

    if (normalized == rejectPhrase) {
      _invalidateVoiceApprovalPrompt();
      await _speak(
        'Your action-specific rejection was received. I will reject this action.',
      );
      await _rejectAgentAction(taskId);
      return;
    }

    // Verify the exact action against the trusted backend immediately before
    // using the existing approval endpoint.
    try {
      final request = await httpClient.getUrl(
        Uri.parse('$apiBaseUrl/api/agent/plans/$planId/approvals'),
      );
      _applyApiAuthentication(request);

      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );
      final raw = await response.transform(utf8.decoder).join();
      final body = jsonDecode(raw);

      if (response.statusCode != 200 || body is! Map) {
        throw Exception('Could not verify the pending action');
      }

      final actions = body['pending_actions'];
      Map<String, dynamic>? currentAction;

      if (actions is List) {
        for (final item in actions.whereType<Map>()) {
          final candidate = Map<String, dynamic>.from(item);
          final candidateId =
              (candidate['task_id'] ??
                      candidate['id'] ??
                      candidate['task'] ??
                      '')
                  .toString();

          if (candidateId == taskId) {
            currentAction = candidate;
            break;
          }
        }
      }

      if (currentAction == null ||
          _approvalFingerprint(currentAction) != fingerprint) {
        _invalidateVoiceApprovalPrompt();
        await _speak(
          'The action details changed since I described them. '
          'Nothing was approved. I will read the updated action.',
        );
        await _loadPendingApprovals(planId);
        return;
      }

      _invalidateVoiceApprovalPrompt();
      await _speak(
        'The approval phrase is verified. Submitting your approval now.',
      );
      await _approveAgentAction(taskId);

      if (mounted && agentError == null) {
        await _speak(
          'Approval was accepted by the RAHL controller. '
          'I am waiting for execution and verification. '
          'The action is not yet reported as complete.',
        );
      }
    } catch (error) {
      if (!mounted) return;

      _invalidateVoiceApprovalPrompt();
      setState(() {
        agentError = 'Voice approval verification failed: $error';
      });

      await _speak(
        'I could not verify the pending action with the RAHL controller. '
        'Nothing was approved. Please refresh the approval panel.',
      );
    }
  }

  Future<void> _approveAgentAction(String taskId) async {
    _invalidateVoiceApprovalPrompt();
    final planId = agentPlanId;
    if (planId == null || approvalActionBusy != null) return;

    setState(() => approvalActionBusy = taskId);

    try {
      final request = await httpClient.postUrl(
        Uri.parse('$apiBaseUrl/api/agent/plans/$planId/approve/$taskId'),
      );
      _applyApiAuthentication(request);

      final response = await request.close().timeout(
        const Duration(seconds: 60),
      );
      final raw = await response.transform(utf8.decoder).join();
      final body = raw.isNotEmpty ? jsonDecode(raw) : <String, dynamic>{};

      if (response.statusCode < 200 ||
          response.statusCode >= 300 ||
          body is! Map) {
        throw Exception(
          body is Map
              ? (body['detail'] ?? body['message'] ?? 'Approval failed')
              : 'Approval failed (${response.statusCode})',
        );
      }

      if (!mounted) return;

      setState(() {
        agentStatus = (body['status'] ?? 'running').toString();
        agentError = null;
      });

      await _loadPendingApprovals(planId);
    } catch (e) {
      if (!mounted) return;
      setState(() => agentError = 'Approval failed: $e');
    } finally {
      if (mounted) {
        setState(() => approvalActionBusy = null);
      }
    }
  }

  Future<void> _rejectAgentAction(String taskId) async {
    _invalidateVoiceApprovalPrompt();
    final planId = agentPlanId;
    if (planId == null || approvalActionBusy != null) return;

    setState(() => approvalActionBusy = taskId);

    try {
      final request = await httpClient.postUrl(
        Uri.parse('$apiBaseUrl/api/agent/plans/$planId/reject/$taskId'),
      );
      _applyApiAuthentication(request);
      request.headers.contentType = ContentType.json;
      request.write(
        jsonEncode({
          'reason': 'Rejected by human operator through RAHL frontend.',
        }),
      );

      final response = await request.close().timeout(
        const Duration(seconds: 30),
      );
      final raw = await response.transform(utf8.decoder).join();
      final body = raw.isNotEmpty ? jsonDecode(raw) : <String, dynamic>{};

      if (response.statusCode < 200 ||
          response.statusCode >= 300 ||
          body is! Map) {
        throw Exception(
          body is Map
              ? (body['detail'] ?? body['message'] ?? 'Rejection failed')
              : 'Rejection failed (${response.statusCode})',
        );
      }

      if (!mounted) return;

      setState(() {
        agentStatus = (body['status'] ?? 'needs_attention').toString();
        agentError = null;
      });

      await _loadPendingApprovals(planId);
    } catch (e) {
      if (!mounted) return;
      setState(() => agentError = 'Rejection failed: $e');
    } finally {
      if (mounted) {
        setState(() => approvalActionBusy = null);
      }
    }
  }

  Widget _pendingApprovalsPanel() {
    if (agentStatus != 'awaiting_approval' &&
        pendingApprovals.isEmpty &&
        !approvalsLoading) {
      return const SizedBox.shrink();
    }

    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 14),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: panel,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.orangeAccent.withValues(alpha: 0.65)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.gpp_maybe, color: Colors.orangeAccent),
              const SizedBox(width: 9),
              const Expanded(
                child: Text(
                  'HUMAN APPROVAL REQUIRED',
                  style: TextStyle(
                    color: Colors.orangeAccent,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              if (approvalsLoading)
                const SizedBox(
                  width: 17,
                  height: 17,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            'RAHL is waiting for your decision. Approval executes the requested action; rejection blocks it.',
            style: TextStyle(color: muted, fontSize: 12),
          ),
          if (_voiceApprovalChallenge != null &&
              _voiceApprovalTaskId != null &&
              _voiceApprovalPlanId == agentPlanId) ...[
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: background,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: accent.withValues(alpha: 0.55)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'VOICE APPROVAL CHALLENGE',
                    style: TextStyle(
                      color: accent,
                      fontWeight: FontWeight.bold,
                      fontSize: 11,
                    ),
                  ),
                  const SizedBox(height: 6),
                  SelectableText(
                    _voiceApprovalChallenge!,
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.bold,
                      letterSpacing: 1.4,
                    ),
                  ),
                  const SizedBox(height: 5),
                  Text(
                    heyRahlActive
                        ? 'Say: Hey RAHL, then approve ${_voiceApprovalChallenge!}, or reject ${_voiceApprovalChallenge!}.'
                        : 'Start Hey RAHL to use this spoken challenge. Manual controls remain available.',
                    style: const TextStyle(color: muted, fontSize: 12),
                  ),
                  Align(
                    alignment: Alignment.centerRight,
                    child: TextButton.icon(
                      onPressed: _invalidateVoiceApprovalPrompt,
                      icon: const Icon(Icons.cancel_outlined),
                      label: const Text('CANCEL VOICE PROMPT'),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (pendingApprovals.isEmpty && !approvalsLoading)
            const Padding(
              padding: EdgeInsets.only(top: 12),
              child: Text(
                'No pending approval actions were returned.',
                style: TextStyle(color: muted),
              ),
            ),
          for (final action in pendingApprovals) ...[
            const Divider(height: 24),
            Builder(
              builder: (context) {
                final taskId =
                    (action['task_id'] ?? action['id'] ?? action['task'] ?? '')
                        .toString();
                final toolName =
                    (action['tool_name'] ??
                            action['tool'] ??
                            action['name'] ??
                            'Approval-required action')
                        .toString();
                final arguments = action['arguments'] ?? action['args'] ?? {};
                final busy = approvalActionBusy == taskId;
                final validTask = taskId.isNotEmpty;

                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      toolName,
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        fontSize: 15,
                      ),
                    ),
                    if (validTask)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          'Task: $taskId',
                          style: const TextStyle(color: muted, fontSize: 11),
                        ),
                      ),
                    const SizedBox(height: 8),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: background,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: SelectableText(
                        arguments is String
                            ? arguments
                            : const JsonEncoder.withIndent('  ')
                                  .convert(arguments),
                        style: const TextStyle(
                          fontFamily: 'monospace',
                          fontSize: 11,
                          color: muted,
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 10,
                      runSpacing: 8,
                      children: [
                        FilledButton.icon(
                          onPressed: validTask && approvalActionBusy == null
                              ? () => _approveAgentAction(taskId)
                              : null,
                          icon: busy
                              ? const SizedBox(
                                  width: 15,
                                  height: 15,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                )
                              : const Icon(Icons.check_circle_outline),
                          label: const Text('APPROVE & EXECUTE'),
                        ),
                        OutlinedButton.icon(
                          onPressed: validTask && approvalActionBusy == null
                              ? () => _rejectAgentAction(taskId)
                              : null,
                          icon: const Icon(Icons.block),
                          label: const Text('REJECT'),
                        ),
                      ],
                    ),
                  ],
                );
              },
            ),
          ],
        ],
      ),
    );
  }

  Widget _agentActivityPage() {
    final active = agentRunning || agentStarting;
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Autonomous Agent',
            style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          const Text(
            'Give RAHL an objective and monitor its real execution.',
            style: TextStyle(color: muted),
          ),
          const SizedBox(height: 22),
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(
              color: panel,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: const Color(0xFF26364D)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'YOUR OBJECTIVE',
                  style: TextStyle(
                    color: accent,
                    fontWeight: FontWeight.bold,
                    letterSpacing: 1.2,
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: objectiveController,
                  minLines: 3,
                  maxLines: 5,
                  enabled: !active,
                  decoration: InputDecoration(
                    hintText: 'Tell RAHL what you want it to accomplish...',
                    filled: true,
                    fillColor: background,
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(10),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: backendOnline && !active ? startAgentRun : null,
                    icon: Icon(active ? Icons.hourglass_top : Icons.play_arrow),
                    label: Text(
                      agentStarting
                          ? 'SUBMITTING...'
                          : agentRunning
                          ? 'AGENT RUNNING'
                          : 'START AGENT',
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),
          Row(
            children: [
              const Text(
                'EXECUTION STATUS',
                style: TextStyle(color: accent, fontWeight: FontWeight.bold),
              ),
              const Spacer(),
              Text(
                agentStatus.toUpperCase(),
                style: const TextStyle(color: muted),
              ),
            ],
          ),
          if (agentJobId != null)
            SelectableText(
              'Job: $agentJobId',
              style: const TextStyle(color: muted, fontSize: 11),
            ),
          if (agentPlanId != null)
            SelectableText(
              'Plan: $agentPlanId',
              style: const TextStyle(color: muted, fontSize: 11),
            ),
          if (agentError != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                agentError!,
                style: const TextStyle(color: Colors.redAccent),
              ),
            ),
          const SizedBox(height: 12),
          _pendingApprovalsPanel(),
          Expanded(
            child: Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: panel,
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: const Color(0xFF26364D)),
              ),
              child: agentEvents.isEmpty
                  ? const Center(
                      child: Text(
                        'RAHL execution events will appear here.',
                        style: TextStyle(color: muted),
                      ),
                    )
                  : ListView.builder(
                      itemCount: agentEvents.length,
                      itemBuilder: (context, index) {
                        final event = agentEvents[index];
                        final message =
                            event['message']?.toString() ?? 'Agent event';
                        final type = event['event_type']?.toString() ?? 'event';
                        final details = event['details'];
                        return ListTile(
                          dense: true,
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(
                            Icons.circle,
                            color: accent,
                            size: 10,
                          ),
                          title: Text(message),
                          subtitle: Text(
                            '$type${details is Map && details.isNotEmpty ? ' • ${details.toString()}' : ''}',
                            maxLines: 3,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(color: muted, fontSize: 11),
                          ),
                        );
                      },
                    ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> loadReports() async {
    setState(() {
      reportsLoading = true;
      reportsError = null;
    });

    try {
      final request = await httpClient.getUrl(
        Uri.parse('$apiBaseUrl/api/agent/reports?limit=50'),
      );
      _applyApiAuthentication(request);
      final response = await request.close();
      final body = await response.transform(utf8.decoder).join();

      if (response.statusCode != 200) {
        throw Exception('Server returned ${response.statusCode}');
      }

      final data = jsonDecode(body) as Map<String, dynamic>;
      final items = (data['reports'] as List? ?? []);
      if (!mounted) return;

      setState(() {
        reports = items
            .map((item) => Map<String, dynamic>.from(item as Map))
            .toList();
        reportsLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        reportsError = e.toString();
        reportsLoading = false;
      });
    }
  }

  Widget _reportsPage() {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Expanded(
                child: Text(
                  'Reports Centre',
                  style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
                ),
              ),
              IconButton(
                tooltip: 'Refresh reports',
                onPressed: reportsLoading ? null : loadReports,
                icon: const Icon(Icons.refresh),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text('Stored agent reports: ${reports.length}'),
          const SizedBox(height: 20),
          if (reportsLoading)
            const Center(child: CircularProgressIndicator())
          else if (reportsError != null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text('Could not load reports: $reportsError'),
              ),
            )
          else if (reports.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(20),
                child: Text(
                  'No reports found yet. Complete an agent task to generate a report.',
                ),
              ),
            )
          else
            ...reports.map(_reportDetail),
        ],
      ),
    );
  }

  String _reportNarrationValue(dynamic value) {
    if (value == null) return '';
    if (value is List) {
      return value.map((item) => item.toString()).join('. ');
    }
    if (value is Map) {
      return const JsonEncoder.withIndent(' ').convert(value);
    }
    return value.toString();
  }

  Future<void> _readReportAloud(Map<String, dynamic> report) async {
    final sections = <String>[
      'Report: ${report['title'] ?? 'Agent Report'}.',
      'Objective: ${_reportNarrationValue(report['objective'])}.',
      'Executive summary: ${_reportNarrationValue(report['executive_summary'])}.',
      'Findings: ${_reportNarrationValue(report['findings'])}.',
      'Conclusions: ${_reportNarrationValue(report['conclusions'])}.',
      'Limitations: ${_reportNarrationValue(report['limitations'])}.',
    ];

    final narration = sections
        .where((section) => !section.endsWith(': .'))
        .join(' ');

    await _speak(
      narration.length > 7000
          ? '${narration.substring(0, 7000)}. The remaining report is available on screen.'
          : narration,
    );
  }

  Widget _reportDetail(Map<String, dynamic> report) {
    final title = report['title']?.toString() ?? 'Agent Report';
    final date = report['created_at']?.toString() ?? '';
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: ExpansionTile(
        title: Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
        subtitle: Text(date),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: Wrap(
              spacing: 8,
              children: [
                TextButton.icon(
                  onPressed: () => _readReportAloud(report),
                  icon: const Icon(Icons.volume_up),
                  label: const Text('Read report aloud'),
                ),
                TextButton.icon(
                  onPressed: _stopSpeaking,
                  icon: const Icon(Icons.stop_circle_outlined),
                  label: const Text('Stop speaking'),
                ),
              ],
            ),
          ),
          _reportField('Objective', report['objective']),
          _reportField('Executive Summary', report['executive_summary']),
          _reportField('Findings', report['findings']),
          _reportField('Conclusions', report['conclusions']),
          _reportField('Limitations', report['limitations']),
          _reportField('Evidence', report['evidence']),
          _reportField('Report ID', report['report_id']),
          _reportField('Plan ID', report['plan_id']),
        ],
      ),
    );
  }

  Widget _reportField(String label, dynamic value) {
    if (value == null || value.toString().isEmpty) {
      return const SizedBox.shrink();
    }
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Align(
        alignment: Alignment.centerLeft,
        child: SelectableText('$label\\n${value.toString()}'),
      ),
    );
  }

  Future<void> _refreshAndroidAccessibility() async {
    try {
      final result = await androidChannel.invokeMapMethod<String, dynamic>(
        'isEnabled',
      );
      if (!mounted) return;

      setState(() {
        androidAccessibilityEnabled = result?['enabled'] == true;
        androidAccessibilityConnected = result?['connected'] == true;
        androidControlStatus = androidAccessibilityConnected
            ? 'RAHL accessibility service is connected.'
            : androidAccessibilityEnabled
            ? 'Permission is enabled. Waiting for the service to connect.'
            : 'Accessibility permission needs to be enabled.';
      });
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(
        () => androidControlStatus = 'Android status error: ${e.message}',
      );
    } catch (e) {
      if (!mounted) return;
      setState(() => androidControlStatus = 'Android status unavailable: $e');
    }
  }

  Future<void> _openAndroidAccessibilitySettings() async {
    try {
      await androidChannel.invokeMethod<bool>('openSettings');
      if (!mounted) return;
      setState(() {
        androidControlStatus =
            'Enable RAHL in Android Accessibility settings, then return here.';
      });
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(
        () => androidControlStatus = 'Could not open settings: ${e.message}',
      );
    }
  }

  Future<void> _inspectAndroidScreen() async {
    if (!mounted) return;
    setState(() => androidControlBusy = true);

    try {
      final result = await androidChannel.invokeMapMethod<String, dynamic>(
        'screen',
      );

      final rawElements = result?['elements'];
      final elements = rawElements is List
          ? rawElements
                .whereType<Map>()
                .map((item) => Map<String, dynamic>.from(item))
                .toList()
          : <Map<String, dynamic>>[];

      if (!mounted) return;
      setState(() {
        androidForegroundPackage =
            (result?['packageName'] ?? result?['package'] ?? '').toString();
        androidScreenElements = elements;
        androidControlStatus = elements.isEmpty
            ? 'Screen inspected. No accessible UI elements were returned.'
            : 'Screen inspected: ${elements.length} accessible elements found.';
      });
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(
        () => androidControlStatus = 'Screen inspection failed: ${e.message}',
      );
    } catch (e) {
      if (!mounted) return;
      setState(() => androidControlStatus = 'Screen inspection failed: $e');
    } finally {
      if (mounted) setState(() => androidControlBusy = false);
    }
  }

  Future<void> _tapAndroidElement(int index) async {
    try {
      await androidChannel.invokeMethod<bool>('tapNode', <String, dynamic>{
        'index': index,
      });
      await Future.delayed(const Duration(milliseconds: 350));
      await _inspectAndroidScreen();
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => androidControlStatus = 'Tap failed: ${e.message}');
    }
  }

  Future<void> _typeAndroidText() async {
    final value = androidTextController.text;
    if (value.isEmpty || androidControlBusy) return;

    setState(() {
      androidControlBusy = true;
      androidControlStatus = 'Sending text to the focused Android field...';
    });

    try {
      final result = await androidChannel.invokeMapMethod<String, dynamic>(
        'typeText',
        <String, dynamic>{'text': value},
      );

      final success = result?['success'] == true;
      final verified = result?['verified'] == true;
      final reason =
          (result?['reason'] ?? 'Android returned no verification result')
              .toString();

      if (!mounted) return;

      if (success && verified) {
        androidTextController.clear();
        setState(() {
          androidControlStatus =
              'Text entered and verified (${result?['characters'] ?? value.length} characters).';
        });
      } else {
        setState(() {
          androidControlStatus =
              'Text input not verified: $reason. '
              'Your text has been preserved.';
        });
      }
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() {
        androidControlStatus =
            'Text input failed: ${e.message}. '
            'Your text has been preserved.';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        androidControlStatus =
            'Text input failed: $e. '
            'Your text has been preserved.';
      });
    } finally {
      if (mounted) {
        setState(() => androidControlBusy = false);
      }
    }
  }

  Future<void> _androidNavigation(String action) async {
    try {
      await androidChannel.invokeMethod<bool>('globalAction', <String, dynamic>{
        'action': action,
      });
      await Future.delayed(const Duration(milliseconds: 300));
      await _inspectAndroidScreen();
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() => androidControlStatus = 'Navigation failed: ${e.message}');
    }
  }

  List<Map<String, dynamic>> _matchingAndroidElements() {
    final query = androidSemanticQueryController.text.trim();
    if (query.isEmpty) return [];

    final key = switch (androidSemanticSelector) {
      'description' => 'contentDescription',
      'resource_id' => 'resourceId',
      _ => 'text',
    };

    return androidScreenElements.where((element) {
      final value = (element[key] ?? '').toString().trim();
      return value.isNotEmpty && value.toLowerCase() == query.toLowerCase();
    }).toList();
  }

  Future<void> _searchAndroidSemanticElement() async {
    if (androidControlBusy) return;

    final query = androidSemanticQueryController.text.trim();
    if (query.isEmpty) {
      setState(() {
        androidSemanticMatches = [];
        androidControlStatus = 'Enter an exact element value to search.';
      });
      return;
    }

    await _inspectAndroidScreen();
    if (!mounted) return;

    final matches = _matchingAndroidElements();

    setState(() {
      androidSemanticMatches = matches;
      if (matches.isEmpty) {
        androidControlStatus = 'No exact matches found for "$query".';
      } else if (matches.length > 1) {
        androidControlStatus =
            '${matches.length} exact matches found. Selection is ambiguous; no tap performed.';
      } else if (matches.first['clickable'] != true) {
        androidControlStatus =
            'One exact match found, but it is not clickable.';
      } else {
        androidControlStatus =
            'One exact clickable match found. Review it before tapping.';
      }
    });
  }

  Future<void> _tapAndroidSemanticElement() async {
    if (androidControlBusy) return;

    final query = androidSemanticQueryController.text.trim();
    if (query.isEmpty) return;

    // Refresh immediately before resolving the index to avoid stale nodes.
    await _inspectAndroidScreen();
    if (!mounted) return;

    final matches = _matchingAndroidElements();

    if (matches.length != 1) {
      setState(() {
        androidSemanticMatches = matches;
        androidControlStatus = matches.isEmpty
            ? 'Tap cancelled: no exact match on the refreshed screen.'
            : 'Tap cancelled: ${matches.length} exact matches are ambiguous.';
      });
      return;
    }

    final element = matches.single;
    if (element['clickable'] != true) {
      setState(() {
        androidSemanticMatches = matches;
        androidControlStatus =
            'Tap cancelled: the uniquely matched element is not clickable.';
      });
      return;
    }

    final rawIndex = element['index'];
    if (rawIndex is! num) {
      setState(() {
        androidControlStatus = 'Tap cancelled: the matched element has no valid accessibility index.';
      });
      return;
    }

    setState(() {
      androidSemanticMatches = matches;
      androidControlStatus = 'Tapping the uniquely matched element...';
    });

    await _tapAndroidElement(rawIndex.toInt());
  }

  Widget _androidControlCard() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Universal Android Control',
              style: TextStyle(fontSize: 21, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            const Text(
              'Allow RAHL to inspect and interact with app interfaces on this device. '
              'Android requires you to enable its Accessibility service manually.',
              style: TextStyle(color: muted, height: 1.4),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Icon(
                  androidAccessibilityConnected
                      ? Icons.verified
                      : Icons.info_outline,
                  color: androidAccessibilityConnected
                      ? Colors.greenAccent
                      : Colors.orangeAccent,
                ),
                const SizedBox(width: 10),
                Expanded(child: Text(androidControlStatus)),
              ],
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.icon(
                  onPressed: _openAndroidAccessibilitySettings,
                  icon: const Icon(Icons.accessibility_new),
                  label: const Text('Enable accessibility'),
                ),
                OutlinedButton.icon(
                  onPressed: _refreshAndroidAccessibility,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Refresh status'),
                ),
                OutlinedButton.icon(
                  onPressed:
                      androidControlBusy || !androidAccessibilityConnected
                      ? null
                      : _inspectAndroidScreen,
                  icon: const Icon(Icons.screen_search_desktop),
                  label: const Text('Inspect current screen'),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (androidForegroundPackage.isNotEmpty)
              SelectableText(
                'Foreground app: $androidForegroundPackage',
                style: const TextStyle(fontSize: 12, color: muted),
              ),
            if (androidAccessibilityConnected) ...[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  OutlinedButton(
                    onPressed: () => _androidNavigation('BACK'),
                    child: const Text('Back'),
                  ),
                  OutlinedButton(
                    onPressed: () => _androidNavigation('HOME'),
                    child: const Text('Home'),
                  ),
                  OutlinedButton(
                    onPressed: () => _androidNavigation('RECENTS'),
                    child: const Text('Recent apps'),
                  ),
                  OutlinedButton(
                    onPressed: () => _androidNavigation('NOTIFICATIONS'),
                    child: const Text('Notifications'),
                  ),
                ],
              ),
              const SizedBox(height: 14),
              TextField(
                controller: androidTextController,
                decoration: InputDecoration(
                  labelText: 'Text for the focused Android field',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    tooltip: 'Enter text',
                    onPressed: _typeAndroidText,
                    icon: const Icon(Icons.send),
                  ),
                ),
                onSubmitted: (_) => _typeAndroidText(),
              ),
            ],
            if (androidAccessibilityConnected) ...[
              const SizedBox(height: 18),
              const Divider(),
              const Text(
                'Semantic Element Finder',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
              ),
              const SizedBox(height: 6),
              const Text(
                'Find an exact UI element by its visible text, accessibility '
                'description, or resource ID. Ambiguous matches are never tapped.',
                style: TextStyle(color: muted, height: 1.4),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: androidSemanticSelector,
                decoration: const InputDecoration(
                  labelText: 'Search field',
                  border: OutlineInputBorder(),
                ),
                items: const [
                  DropdownMenuItem(value: 'text', child: Text('Visible text')),
                  DropdownMenuItem(
                    value: 'description',
                    child: Text('Accessibility description'),
                  ),
                  DropdownMenuItem(
                    value: 'resource_id',
                    child: Text('Resource ID'),
                  ),
                ],
                onChanged: androidControlBusy
                    ? null
                    : (value) {
                        if (value == null) return;
                        setState(() {
                          androidSemanticSelector = value;
                          androidSemanticMatches = [];
                        });
                      },
              ),
              const SizedBox(height: 10),
              TextField(
                controller: androidSemanticQueryController,
                decoration: const InputDecoration(
                  labelText: 'Exact element value',
                  hintText: 'Enter visible text, description, or resource ID',
                  border: OutlineInputBorder(),
                ),
                onChanged: (_) {
                  if (androidSemanticMatches.isNotEmpty) {
                    setState(() => androidSemanticMatches = []);
                  }
                },
                onSubmitted: (_) => _searchAndroidSemanticElement(),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  FilledButton.icon(
                    onPressed: androidControlBusy
                        ? null
                        : _searchAndroidSemanticElement,
                    icon: const Icon(Icons.manage_search),
                    label: const Text('Find exact match'),
                  ),
                  OutlinedButton.icon(
                    onPressed:
                        androidControlBusy ||
                            androidSemanticMatches.length != 1 ||
                            androidSemanticMatches.single['clickable'] != true
                        ? null
                        : _tapAndroidSemanticElement,
                    icon: const Icon(Icons.ads_click),
                    label: const Text('Tap unique match'),
                  ),
                ],
              ),
              if (androidSemanticMatches.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(
                  '${androidSemanticMatches.length} exact match(es)',
                  style: const TextStyle(color: accent),
                ),
                ...androidSemanticMatches.map((element) {
                  final label =
                      (element['text'] ??
                              element['contentDescription'] ??
                              element['resourceId'] ??
                              element['className'] ??
                              'UI element')
                          .toString();
                  return ListTile(
                    dense: true,
                    leading: Icon(
                      element['clickable'] == true
                          ? Icons.touch_app
                          : Icons.widgets_outlined,
                    ),
                    title: Text(
                      label,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      element['clickable'] == true
                          ? 'Clickable'
                          : 'Not clickable',
                    ),
                  );
                }),
              ],
            ],
            if (androidScreenElements.isNotEmpty) ...[
              const SizedBox(height: 18),
              const Divider(),
              const Text(
                'Accessible screen elements',
                style: TextStyle(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 8),
              ...androidScreenElements.take(40).toList().asMap().entries.map((
                entry,
              ) {
                final item = entry.value;
                final label =
                    [
                          item['text'],
                          item['contentDescription'],
                          item['resourceId'],
                        ]
                        .where(
                          (value) =>
                              value != null &&
                              value.toString().trim().isNotEmpty,
                        )
                        .map((value) => value.toString())
                        .join(' · ');
                final clickable = item['clickable'] == true;
                final index = item['index'] is num
                    ? (item['index'] as num).toInt()
                    : entry.key;

                return ListTile(
                  dense: true,
                  leading: Icon(
                    clickable ? Icons.touch_app : Icons.widgets_outlined,
                    size: 19,
                  ),
                  title: Text(
                    label.isEmpty
                        ? (item['className'] ?? 'UI element').toString()
                        : label,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    '${item['className'] ?? 'Element'}'
                    '${item['editable'] == true ? ' · editable' : ''}'
                    '${item['scrollable'] == true ? ' · scrollable' : ''}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  trailing: clickable
                      ? IconButton(
                          tooltip: 'Tap this element',
                          onPressed: androidControlBusy
                              ? null
                              : () => _tapAndroidElement(index),
                          icon: const Icon(Icons.ads_click),
                        )
                      : null,
                );
              }),
            ],
          ],
        ),
      ),
    );
  }

  Future<void> loadCommunicationCapabilities() async {
    if (communicationLoading) return;

    setState(() {
      communicationLoading = true;
      communicationError = null;
    });

    try {
      final request = await httpClient.getUrl(
        Uri.parse('$apiBaseUrl/api/communication/capabilities'),
      );
      _applyApiAuthentication(request);

      final response = await request.close().timeout(
        const Duration(seconds: 30),
      );
      final raw = await response.transform(utf8.decoder).join();
      final body = jsonDecode(raw);

      if (response.statusCode != 200 || body is! Map) {
        throw Exception(
          body is Map
              ? (body['detail'] ?? 'Discovery failed').toString()
              : 'Discovery failed (${response.statusCode})',
        );
      }

      final apps = body['applications'];

      if (!mounted) return;

      setState(() {
        communicationDiscovery = Map<String, dynamic>.from(body);
        communicationApps = apps is List
            ? apps
                  .whereType<Map>()
                  .map((item) => Map<String, dynamic>.from(item))
                  .toList()
            : [];
        communicationLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        communicationLoading = false;
        communicationError = e.toString();
      });
    }
  }

  Widget _communicationPage() {
    final counts = communicationDiscovery['intent_handler_counts'];
    final limitations = communicationDiscovery['capability_limitations'];

    Widget countCard(String title, dynamic value, IconData icon) {
      return Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: panel,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: const Color(0xFF26364D)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: accent),
            const SizedBox(height: 8),
            Text(
              '${value ?? 0}',
              style: const TextStyle(fontSize: 23, fontWeight: FontWeight.bold),
            ),
            Text(title, style: const TextStyle(color: muted, fontSize: 11)),
          ],
        ),
      );
    }

    return SingleChildScrollView(
      padding: const EdgeInsets.all(22),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Expanded(
                child: Text(
                  'Universal Communication',
                  style: TextStyle(fontSize: 23, fontWeight: FontWeight.bold),
                ),
              ),
              IconButton(
                tooltip: 'Refresh discovery',
                onPressed: communicationLoading
                    ? null
                    : loadCommunicationCapabilities,
                icon: const Icon(Icons.refresh),
              ),
            ],
          ),
          const SizedBox(height: 6),
          const Text(
            'Discover communication applications and Android intent handlers.',
            style: TextStyle(color: muted),
          ),
          const SizedBox(height: 18),

          if (communicationLoading)
            const Center(child: CircularProgressIndicator()),

          if (communicationError != null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: panel,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(
                communicationError!,
                style: const TextStyle(color: Colors.orangeAccent),
              ),
            ),

          if (communicationDiscovery.isNotEmpty) ...[
            Text(
              'DEVICE: ${communicationDiscovery['device'] ?? 'Unknown'}',
              style: const TextStyle(
                color: accent,
                fontWeight: FontWeight.bold,
              ),
            ),
            const SizedBox(height: 12),
            LayoutBuilder(
              builder: (context, constraints) {
                final columns = constraints.maxWidth > 650 ? 4 : 2;
                return GridView.count(
                  crossAxisCount: columns,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  crossAxisSpacing: 10,
                  mainAxisSpacing: 10,
                  childAspectRatio: 1.65,
                  children: [
                    countCard(
                      'Applications',
                      communicationDiscovery['application_count'],
                      Icons.apps,
                    ),
                    countCard(
                      'Text sharing',
                      counts is Map ? counts['text_share'] : 0,
                      Icons.share,
                    ),
                    countCard(
                      'SMS handlers',
                      counts is Map ? counts['sms_intent'] : 0,
                      Icons.sms_outlined,
                    ),
                    countCard(
                      'Email handlers',
                      counts is Map ? counts['email_intent'] : 0,
                      Icons.email_outlined,
                    ),
                  ],
                );
              },
            ),
            const SizedBox(height: 22),
            const Text(
              'DISCOVERED APPLICATIONS',
              style: TextStyle(color: accent, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 10),

            for (final app in communicationApps)
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 9),
                padding: const EdgeInsets.all(13),
                decoration: BoxDecoration(
                  color: panel,
                  borderRadius: BorderRadius.circular(11),
                  border: Border.all(color: const Color(0xFF26364D)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      (app['name'] ?? app['package'] ?? 'Unknown app')
                          .toString(),
                      style: const TextStyle(fontWeight: FontWeight.bold),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      (app['package'] ?? '').toString(),
                      style: const TextStyle(color: muted, fontSize: 11),
                    ),
                    const SizedBox(height: 9),
                    Wrap(
                      spacing: 7,
                      runSpacing: 6,
                      children: [
                        for (final capability
                            in (app['discovered_capabilities'] is List
                                ? app['discovered_capabilities'] as List
                                : const []))
                          Chip(
                            visualDensity: VisualDensity.compact,
                            label: Text(
                              capability.toString().replaceAll('_', ' '),
                              style: const TextStyle(fontSize: 10),
                            ),
                            backgroundColor: accent.withValues(alpha: 0.12),
                          ),
                      ],
                    ),
                    const Text(
                      'Intent discovered — actual sending not verified.',
                      style: TextStyle(color: muted, fontSize: 10),
                    ),
                  ],
                ),
              ),

            const SizedBox(height: 18),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(15),
              decoration: BoxDecoration(
                color: panel,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: Colors.orangeAccent.withValues(alpha: 0.6),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Row(
                    children: [
                      Icon(Icons.shield_outlined, color: Colors.orangeAccent),
                      SizedBox(width: 8),
                      Text(
                        'CAPABILITY VERIFICATION',
                        style: TextStyle(
                          color: Colors.orangeAccent,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  for (final entry
                      in (limitations is Map
                          ? limitations.entries
                          : <MapEntry<String, dynamic>>[]))
                    Padding(
                      padding: const EdgeInsets.only(bottom: 5),
                      child: Text(
                        '${entry.key.replaceAll('_', ' ')}: ${entry.value}',
                        style: const TextStyle(color: muted, fontSize: 12),
                      ),
                    ),
                  const SizedBox(height: 8),
                  const Text(
                    'Discovery does not send messages. Recipient resolution, exact message preparation, sending and delivery require separate verification and explicit approval.',
                    style: TextStyle(fontSize: 12, height: 1.5),
                  ),
                ],
              ),
            ),
          ],

          if (!communicationLoading &&
              communicationDiscovery.isEmpty &&
              communicationError == null)
            Center(
              child: FilledButton.icon(
                onPressed: loadCommunicationCapabilities,
                icon: const Icon(Icons.radar),
                label: const Text('DISCOVER COMMUNICATION APPS'),
              ),
            ),
        ],
      ),
    );
  }

  Future<Map<String, dynamic>> _proactiveRequest(
    String method,
    String endpoint, {
    Map<String, dynamic>? body,
  }) async {
    final uri = Uri.parse('$apiBaseUrl$endpoint');
    late HttpClientRequest request;

    switch (method) {
      case 'GET':
        request = await httpClient.getUrl(uri);
        break;
      case 'PUT':
        request = await httpClient.putUrl(uri);
        break;
      case 'POST':
        request = await httpClient.postUrl(uri);
        break;
      default:
        throw ArgumentError('Unsupported proactive request method.');
    }

    _applyApiAuthentication(request);

    if (body != null) {
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode(body));
    }

    final response = await request.close();
    final responseText = await response.transform(utf8.decoder).join();

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw HttpException(
        'Proactive API returned ${response.statusCode}: $responseText',
        uri: uri,
      );
    }

    final decoded = jsonDecode(responseText);
    if (decoded is! Map) {
      throw const FormatException('Invalid proactive API response.');
    }

    return Map<String, dynamic>.from(decoded);
  }

  Future<void> _loadProactiveData() async {
    if (!backendOnline || proactiveLoading) return;

    if (mounted) {
      setState(() => proactiveLoading = true);
    }

    try {
      final settings = await _proactiveRequest(
        'GET',
        '/api/proactive/settings',
      );
      final opportunities = await _proactiveRequest(
        'GET',
        '/api/proactive/opportunities?limit=30',
      );

      final items = opportunities['opportunities'];
      if (!mounted) return;

      setState(() {
        proactiveSettings = {...proactiveSettings, ...settings};
        proactiveOpportunities = items is List
            ? items
                  .whereType<Map>()
                  .map((item) => Map<String, dynamic>.from(item))
                  .toList()
            : [];
        proactiveStatus = 'Proactive conversation connected.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          proactiveStatus = 'Could not load proactive settings: $error';
        });
      }
    } finally {
      if (mounted) {
        setState(() => proactiveLoading = false);
      }
    }
  }

  Future<void> _saveProactiveSettings(Map<String, dynamic> updates) async {
    if (proactiveSaving) return;

    setState(() => proactiveSaving = true);

    try {
      final saved = await _proactiveRequest(
        'PUT',
        '/api/proactive/settings',
        body: updates,
      );

      if (!mounted) return;

      setState(() {
        proactiveSettings = {...proactiveSettings, ...saved};
        proactiveStatus = 'Proactive settings saved.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          proactiveStatus = 'Could not save proactive settings: $error';
        });
      }
    } finally {
      if (mounted) {
        setState(() => proactiveSaving = false);
      }
    }
  }

  Future<void> _updateProactiveOpportunity(String id, String status) async {
    try {
      await _proactiveRequest(
        'POST',
        '/api/proactive/opportunities/${Uri.encodeComponent(id)}/status',
        body: {'status': status},
      );

      if (!mounted) return;

      setState(() {
        proactiveOpportunities.removeWhere(
          (item) => item['id'].toString() == id,
        );
        proactiveStatus = status == 'dismissed'
            ? 'Suggestion dismissed.'
            : 'Suggestion marked as reviewed.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          proactiveStatus = 'Could not update suggestion: $error';
        });
      }
    }
  }

  Widget _proactiveConversationCard() {
    final mode = proactiveSettings['mode'] as String? ?? 'balanced';
    final enabled = proactiveSettings['enabled'] == true;
    final quietHours = proactiveSettings['quiet_hours_enabled'] == true;
    final cooldown =
        (proactiveSettings['cooldown_minutes'] as num?)?.toInt() ?? 120;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.forum_outlined, color: accent),
                const SizedBox(width: 10),
                const Expanded(
                  child: Text(
                    'Proactive Conversation',
                    style: TextStyle(fontSize: 19, fontWeight: FontWeight.bold),
                  ),
                ),
                IconButton(
                  tooltip: 'Refresh proactive settings',
                  onPressed: proactiveLoading ? null : _loadProactiveData,
                  icon: const Icon(Icons.refresh),
                ),
              ],
            ),
            const Text(
              'Control when RAHL can suggest useful conversations. '
              'Suggestions never authorize tools or autonomous actions.',
              style: TextStyle(color: muted, height: 1.4),
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Enable proactive conversation'),
              subtitle: const Text(
                'Allow RAHL to identify useful opportunities.',
              ),
              value: enabled,
              onChanged: proactiveSaving
                  ? null
                  : (value) => _saveProactiveSettings({'enabled': value}),
            ),
            const Divider(),
            const Text(
              'Conversation mode',
              style: TextStyle(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            DropdownButtonFormField<String>(
              initialValue: {'reactive', 'balanced', 'proactive'}.contains(mode)
                  ? mode
                  : 'balanced',
              decoration: const InputDecoration(border: OutlineInputBorder()),
              items: const [
                DropdownMenuItem(
                  value: 'reactive',
                  child: Text('Reactive — respond when addressed'),
                ),
                DropdownMenuItem(
                  value: 'balanced',
                  child: Text('Balanced — occasional useful suggestions'),
                ),
                DropdownMenuItem(
                  value: 'proactive',
                  child: Text('Proactive — identify more opportunities'),
                ),
              ],
              onChanged: !enabled || proactiveSaving
                  ? null
                  : (value) {
                      if (value != null) {
                        _saveProactiveSettings({'mode': value});
                      }
                    },
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Quiet hours'),
              subtitle: Text(
                'Prevent proactive suggestions from being surfaced '
                'between ${proactiveSettings['quiet_start'] ?? '22:00'} '
                'and ${proactiveSettings['quiet_end'] ?? '07:00'}.',
              ),
              value: quietHours,
              onChanged: proactiveSaving
                  ? null
                  : (value) =>
                        _saveProactiveSettings({'quiet_hours_enabled': value}),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.schedule),
              title: const Text('Suggestion cooldown'),
              subtitle: const Text('Minimum time between suggestions'),
              trailing: DropdownButton<int>(
                value: [30, 60, 120, 240, 480].contains(cooldown)
                    ? cooldown
                    : 120,
                items: const [30, 60, 120, 240, 480]
                    .map(
                      (minutes) => DropdownMenuItem(
                        value: minutes,
                        child: Text('$minutes min'),
                      ),
                    )
                    .toList(),
                onChanged: proactiveSaving
                    ? null
                    : (value) {
                        if (value != null) {
                          _saveProactiveSettings({'cooldown_minutes': value});
                        }
                      },
              ),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.public),
              title: const Text('Timezone'),
              subtitle: Text(
                proactiveSettings['timezone']?.toString() ?? 'Africa/Nairobi',
              ),
            ),
            const ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.notifications_off_outlined),
              title: Text('Interruptions disabled'),
              subtitle: Text('RAHL will not interrupt active conversations.'),
            ),
            const Divider(),
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Conversation suggestions',
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                Text('${proactiveOpportunities.length} pending'),
              ],
            ),
            if (proactiveLoading)
              const LinearProgressIndicator()
            else if (proactiveOpportunities.isEmpty)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 14),
                child: Text(
                  'No pending suggestions.',
                  style: TextStyle(color: muted),
                ),
              )
            else
              ...proactiveOpportunities.map((item) {
                final id = item['id']?.toString() ?? '';
                return ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(item['title']?.toString() ?? 'Suggestion'),
                  subtitle: Text(
                    item['message']?.toString() ?? '',
                    maxLines: 4,
                    overflow: TextOverflow.ellipsis,
                  ),
                  trailing: PopupMenuButton<String>(
                    tooltip: 'Suggestion actions',
                    onSelected: (action) {
                      _updateProactiveOpportunity(id, action);
                    },
                    itemBuilder: (context) => const [
                      PopupMenuItem(
                        value: 'delivered',
                        child: Text('Mark reviewed'),
                      ),
                      PopupMenuItem(value: 'dismissed', child: Text('Dismiss')),
                    ],
                  ),
                );
              }),
            const SizedBox(height: 8),
            Text(
              proactiveStatus,
              style: const TextStyle(color: muted, fontSize: 12),
            ),
          ],
        ),
      ),
    );
  }

  Widget _settingsPage() {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 680),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _androidControlCard(),
              const SizedBox(height: 20),
              _proactiveConversationCard(),
              const SizedBox(height: 20),
              const Text(
                'RAHL Connection',
                style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 8),
              const Text(
                'Connect this device to your RAHL server. The access token is stored in encrypted device storage.',
                style: TextStyle(color: muted),
              ),
              const SizedBox(height: 24),
              TextField(
                controller: serverUrlController,
                keyboardType: TextInputType.url,
                autocorrect: false,
                decoration: const InputDecoration(
                  labelText: 'RAHL server address',
                  hintText: 'https://your-rahl-server.example',
                  prefixIcon: Icon(Icons.cloud_outlined),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 16),
              TextField(
                controller: apiTokenController,
                obscureText: true,
                autocorrect: false,
                enableSuggestions: false,
                decoration: const InputDecoration(
                  labelText: 'RAHL access token',
                  hintText: 'Enter your server access token',
                  prefixIcon: Icon(Icons.key_outlined),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 20),
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  onPressed: connectionSaving ? null : saveConnectionSettings,
                  icon: connectionSaving
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.save_outlined),
                  label: Text(
                    connectionSaving ? 'Saving...' : 'Save and test connection',
                  ),
                ),
              ),
              const SizedBox(height: 18),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        backendOnline ? Icons.verified_user : Icons.cloud_off,
                        color: backendOnline
                            ? Colors.greenAccent
                            : Colors.orangeAccent,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          '$backendStatus\n$connectionMessage',
                          style: const TextStyle(height: 1.5),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              const Text(
                'Remote connections must use HTTPS. The server must also be configured with the matching access token before authentication can succeed.',
                style: TextStyle(color: muted, fontSize: 12),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _placeholderPage() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(icons[selected], color: accent, size: 55),
          const SizedBox(height: 18),
          Text(
            sections[selected],
            style: const TextStyle(fontSize: 27, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 10),
          const Text(
            'RAHL module interface — integration pending.',
            style: TextStyle(color: muted),
          ),
        ],
      ),
    );
  }
}
