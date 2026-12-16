#!/usr/bin/env python3
"""
Offline AI Audio Engine - Android Native Only
==============================================
Authors: Sunni (Sir) Morningstar & Cael Devo

Single-authority audio subsystem for Android.
NO Termux dependencies - uses native Android APIs only.

Components:
- AndroidTTS: Native Text-to-Speech
- AndroidSpeechRecognizer: Native Speech Recognition
- AudioEngine: Unified coordinator (owned by Runtime)
"""

import logging

from .agora_scheduling import schedule_once as _shared_schedule_once
from .agora_voice import ECHO_TAIL_SECONDS, EchoGuard, pick_installed_voice
from .agora_senses import UtteranceMeter
import threading
import time
from typing import Callable, Dict, Optional
from enum import Enum, auto
from dataclasses import dataclass, replace
import os

logger = logging.getLogger(__name__)

# ============================================================================
# PLATFORM DETECTION
# ============================================================================

# Lazy Kivy imports to avoid crash on Android startup
try:
    from kivy.utils import platform
    IS_ANDROID = platform == 'android'
except ImportError:
    IS_ANDROID = False

# Clock imported lazily in functions where needed
# Safe Clock import for both Kivy and non-Kivy environments
try:
    from kivy.clock import Clock
except ImportError:
    # Fallback for when Kivy isn't initialized yet
    Clock = None

if IS_ANDROID:
    try:
        from jnius import autoclass, PythonJavaClass, java_method
        from android.runnable import run_on_ui_thread
        
        # Core Android Classes
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        TextToSpeech = autoclass('android.speech.tts.TextToSpeech')
        SpeechRecognizer = autoclass('android.speech.SpeechRecognizer')
        RecognizerIntent = autoclass('android.speech.RecognizerIntent')
        Intent = autoclass('android.content.Intent')
        Locale = autoclass('java.util.Locale')
        Bundle = autoclass('android.os.Bundle')
        AudioManager = autoclass('android.media.AudioManager')
        Context = autoclass('android.content.Context')
        JavaString = autoclass('java.lang.String')
        
        JNIUS_AVAILABLE = True
        logger.info("[AUDIO_ENGINE] Android JNI bridge available")
    except Exception as e:
        logger.exception(f"[AUDIO_ENGINE] Android JNI bridge init failed: {e}")
        JNIUS_AVAILABLE = False
else:
    JNIUS_AVAILABLE = False

# ============================================================================
# SAFE SCHEDULING HELPER
# ============================================================================

def schedule_once(callback, delay=0):
    """Safely schedule a callback using Clock or threading fallback.

    Accepts both ``lambda: ...`` and Kivy-style ``lambda dt: ...``.
    """
    _shared_schedule_once(callback, delay)

# ============================================================================
# ENUMERATIONS
# ============================================================================

# Recognizer errors that only mean nobody talked (speech timeout, no match).
QUIET_ERRORS = (6, 7)
RESTART_AFTER_RESULT = 0.1   # seconds before listening again after a result


def fuller_text(final: str, partial: str) -> str:
    """The recognizer's final text, or its last partial when the final dropped words
    the partial had (the final's words appear in order inside a longer partial)."""
    f, p = final.lower().split(), (partial or "").lower().split()
    if not p or len(p) <= len(f):
        return final
    if not f:
        return partial
    for i in range(len(p) - len(f) + 1):
        if p[i:i + len(f)] == f:
            return partial
    return final


class AudioEngineState(Enum):
    """Internal states - NOT the Runtime state machine"""
    UNINITIALIZED = auto()
    INITIALIZING = auto()
    READY = auto()
    LISTENING = auto()
    SPEAKING = auto()
    ERROR = auto()


class TTSEvent(Enum):
    """TTS lifecycle events"""
    STARTED = auto()
    COMPLETED = auto()
    ERROR = auto()


class RecognitionEvent(Enum):
    """Recognition lifecycle events"""
    READY = auto()
    BEGIN_SPEECH = auto()
    END_SPEECH = auto()
    PARTIAL_RESULT = auto()
    FINAL_RESULT = auto()
    ERROR = auto()


# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class VoiceParams:
    """Voice modulation parameters.

    pitch and rate are multipliers of the phone's normal voice: 1.0 is
    normal. The defaults sit a touch slower than normal for clarity. (The
    old mapping, 0.5 + 1.5 * value, turned the 1.0 defaults into double
    pitch and double speed, which is what made the voice a chipmunk.)
    """
    pitch: float = 1.0
    rate: float = 0.92
    volume: float = 1.0
    # The voice lab's mix chain (engine/agora_voice_lab.py): tract, warmth,
    # smoothness, resonance, breath. None speaks straight through the phone.
    mix: Optional[Dict[str, float]] = None

    @staticmethod
    def _clamp(value: float) -> float:
        return max(0.5, min(2.0, float(value)))
    
    def to_android_pitch(self) -> float:
        """Android pitch multiplier (0.5 - 2.0, 1.0 = normal)"""
        return self._clamp(self.pitch)
    
    def to_android_rate(self) -> float:
        """Android speech-rate multiplier (0.5 - 2.0, 1.0 = normal)"""
        return self._clamp(self.rate)


@dataclass  
class RecognitionResult:
    """Speech recognition result"""
    text: str
    confidence: float
    is_partial: bool = False


# ============================================================================
# ANDROID TTS IMPLEMENTATION
# ============================================================================

class AndroidTTSEngine:
    """
    Native Android Text-to-Speech.
    No Termux. No fallbacks.
    """
    
    def __init__(self, language: str = "en-US"):
        self.language = language
        self._state = AudioEngineState.UNINITIALIZED
        self._tts = None
        self._init_listener = None
        self._utterance_listener = None
        self._current_callback: Optional[Callable] = None
        self._init_started = False
        # Speech asked for while the engine is still starting up waits here
        # and is spoken as soon as Android reports the engine ready.
        self._pending = None
        self._watch_token = 0
        # The companion's birth timbre picks one of the phone's voices.
        self._voice_timbre: Optional[float] = None
        self.voice_name: Optional[str] = None
        # A chosen phone voice by name (the admin voice lab); None: the birth pick.
        self._voice_choice: Optional[str] = None
        # The line being rendered through the mix chain, and its player.
        self._mix_job: Optional[dict] = None
        self._player = None
        self.mixed_lines = 0
        self.mix_fallbacks = 0
        
        # Metrics
        self._utterance_count = 0
        self._last_error: Optional[str] = None
        
        # Don't initialize immediately - do it lazily on first use
        # This prevents crashes during app startup when Android isn't ready
        if not IS_ANDROID or not JNIUS_AVAILABLE:
            self._state = AudioEngineState.ERROR
            logger.error("[TTS] Not on Android or JNIUS unavailable - TTS DISABLED")
    
    def _ensure_initialized(self):
        """Lazy initialization - called before any TTS operation"""
        if self._state == AudioEngineState.UNINITIALIZED and not self._init_started:
            if IS_ANDROID and JNIUS_AVAILABLE:
                self._initialize()
            else:
                self._state = AudioEngineState.ERROR
    
    def _initialize(self):
        """Initialize TTS on Android UI thread"""
        self._init_started = True
        self._state = AudioEngineState.INITIALIZING
        
        @run_on_ui_thread
        def _create():
            try:
                activity = PythonActivity.mActivity
                
                # OnInitListener - called when TTS engine is ready
                class OnInitListener(PythonJavaClass):
                    __javainterfaces__ = ['android/speech/tts/TextToSpeech$OnInitListener']
                    __javacontext__ = 'app'
                    
                    def __init__(self, engine):
                        super().__init__()
                        self.engine = engine
                    
                    @java_method('(I)V')
                    def onInit(self, status):
                        """Called from Java thread when TTS is initialized"""
                        try:
                            if status == 0:  # SUCCESS == TextToSpeech.SUCCESS
                                self.engine._on_init_success()
                                self.engine._flush_pending()
                            else:
                                self.engine._on_init_error(f"TTS init failed: {status}")
                        except Exception as e:
                            # Must catch all exceptions to prevent Java crash
                            try:
                                self.engine._state = AudioEngineState.ERROR
                                logger.error(f"[TTS] onInit handler error: {e}")
                            except:
                                pass
                
                self._init_listener = OnInitListener(self)
                self._tts = TextToSpeech(activity, self._init_listener)
                logger.info("[TTS] Initialization started")
                
            except Exception as e:
                self._on_init_error(f"TTS creation failed: {e}")
        
        _create()
    
    def _on_init_success(self):
        """Called when TTS is initialized - may be called from Java thread"""
        try:
            # Set language
            locale = Locale.US
            if "gb" in self.language.lower() or "uk" in self.language.lower():
                locale = Locale.UK
            result = self._tts.setLanguage(locale)
            
            if result < 0:
                logger.warning(f"[TTS] Language '{self.language}' may not be fully supported")

            # The companion's own voice, chosen at birth.
            self._apply_voice()
            
            # Set default parameters
            self._tts.setSpeechRate(0.9)  # Slightly slower for clarity
            self._tts.setPitch(1.0)

            # Speak on the media stream, so the volume buttons control it and
            # it is heard when the ringer is on silent.
            self._use_media_stream()
            
            # Set up completion listener (optional; polling covers failures)
            self._setup_utterance_listener()
            
            self._state = AudioEngineState.READY
            logger.info("[TTS] Ready")
            
        except Exception as e:
            logger.error(f"[TTS] Post-init config failed: {e}")
            self._state = AudioEngineState.ERROR
    
    def choose_voice(self, timbre: float):
        """Use the phone voice that this companion's birth timbre selects."""
        self._voice_timbre = timbre
        if self._state == AudioEngineState.READY and self._tts is not None:
            self._apply_voice()

    def _installed_voices(self):
        """The phone's TTS voices as plain dicts (name, language, country, ...)."""
        voices = []
        java_set = self._tts.getVoices()
        if java_set is None:
            return voices
        for voice in java_set.toArray():
            try:
                locale = voice.getLocale()
                features = voice.getFeatures()
                not_installed = bool(features is not None and features.contains("notInstalled"))
                voices.append({
                    "name": voice.getName(),
                    "language": locale.getLanguage() if locale else "",
                    "country": locale.getCountry() if locale else "",
                    "network": bool(voice.isNetworkConnectionRequired()),
                    "installed": not not_installed,
                    "java": voice,
                })
            except Exception as exc:
                logger.debug(f"[TTS] Skipped a voice: {exc}")
        return voices

    def choose_voice_name(self, name: Optional[str]):
        """Speak with an installed phone voice by name (the voice lab), or go back
        to the one the birth timbre picks (None)."""
        self._voice_choice = name or None
        if self._tts is not None and self._state == AudioEngineState.READY:
            self._apply_voice()

    def voice_names(self):
        """Installed offline voices for this language, by name."""
        if self._tts is None or self._state != AudioEngineState.READY:
            return []
        lang = (self.language or "en-US").split("-")[0].lower()
        try:
            return sorted(v["name"] for v in self._installed_voices()
                          if v.get("installed", True) and not v.get("network", False)
                          and str(v.get("language", "")).lower().startswith(lang))
        except Exception:
            return []

    def _apply_voice(self):
        if (self._voice_timbre is None and not self._voice_choice) or self._tts is None:
            return
        try:
            voices = self._installed_voices()
            name = None
            if self._voice_choice and any(v["name"] == self._voice_choice for v in voices):
                name = self._voice_choice
            elif self._voice_timbre is not None:
                name = pick_installed_voice(voices, self._voice_timbre, self.language)
            if not name:
                logger.info("[TTS] No offline voice to choose from; using the default voice")
                return
            chosen = next(v["java"] for v in voices if v["name"] == name)
            if self._tts.setVoice(chosen) == 0:
                self.voice_name = name
                logger.info(f"[TTS] Birth voice: {name} (of {len(voices)} voices)")
            else:
                logger.warning(f"[TTS] Could not switch to voice {name}")
        except Exception as e:
            logger.warning(f"[TTS] Voice choice failed, using the default voice: {e}")

    def _on_init_error(self, error: str):
        """Handle initialization error - may be called from Java thread"""
        try:
            self._last_error = error
            self._state = AudioEngineState.ERROR
            logger.error(f"[TTS] {error}")
        except:
            pass
    
    def _use_media_stream(self):
        """Route speech to the media stream (USAGE_MEDIA, CONTENT_TYPE_SPEECH)."""
        try:
            AudioAttributes = autoclass('android.media.AudioAttributes')
            Builder = autoclass('android.media.AudioAttributes$Builder')
            attributes = (Builder()
                          .setUsage(AudioAttributes.USAGE_MEDIA)
                          .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                          .build())
            self._tts.setAudioAttributes(attributes)
        except Exception as e:
            logger.warning(f"[TTS] Could not set media audio attributes: {e}")
        try:
            activity = PythonActivity.mActivity

            @run_on_ui_thread
            def _volume_keys():
                try:
                    activity.setVolumeControlStream(AudioManager.STREAM_MUSIC)
                except Exception as exc:
                    logger.debug(f"[TTS] Volume key stream not set: {exc}")
            _volume_keys()
        except Exception as e:
            logger.debug(f"[TTS] Volume key stream not set: {e}")

    def _setup_utterance_listener(self):
        """Listen for the end of each utterance.

        UtteranceProgressListener is an abstract class, which PyJNIus cannot
        implement, so the interface OnUtteranceCompletedListener is used
        instead. If even that is refused, _watch_until_done() still ends
        every utterance by polling isSpeaking().
        """
        engine = self

        class UtteranceCompleted(PythonJavaClass):
            __javainterfaces__ = ['android/speech/tts/TextToSpeech$OnUtteranceCompletedListener']
            __javacontext__ = 'app'

            @java_method('(Ljava/lang/String;)V')
            def onUtteranceCompleted(self, utterance_id):
                try:
                    engine._utterance_done(utterance_id)
                except Exception:
                    pass

        try:
            self._utterance_listener = UtteranceCompleted()
            self._tts.setOnUtteranceCompletedListener(self._utterance_listener)
        except Exception as e:
            self._utterance_listener = None
            logger.warning(f"[TTS] Completion listener unavailable, polling instead: {e}")

    def _utterance_done(self, utterance_id):
        """A spoken line finished, or a line for the mix chain was written."""
        job = self._mix_job
        if job is not None and str(utterance_id) == job["id"]:
            schedule_once(lambda dt: self._mix_written(job), 0)
            return
        self._finish_utterance()

    def _finish_utterance(self):
        """Run the current completion callback once, on the Kivy thread."""
        cb = self._current_callback
        self._current_callback = None
        self._watch_token += 1
        if cb:
            schedule_once(lambda dt: cb(), 0)

    def _watch_until_done(self, text: str):
        """Poll isSpeaking() so an utterance always ends, listener or not."""
        self._watch_token += 1
        token = self._watch_token
        started = time.time()
        limit = 4.0 + len(text) * 0.12
        seen = {"speaking": False}

        def check(dt=None):
            if token != self._watch_token or self._current_callback is None:
                return
            speaking = False
            try:
                speaking = bool(self._tts.isSpeaking())
            except Exception:
                pass
            if speaking:
                seen["speaking"] = True
            waited = time.time() - started
            if (seen["speaking"] and not speaking) or waited > limit or (
                    not seen["speaking"] and waited > 3.0):
                self._finish_utterance()
                return
            schedule_once(check, 0.25)

        schedule_once(check, 0.4)

    def _flush_pending(self):
        """Speak whatever was asked for while the engine was starting."""
        pending, self._pending = self._pending, None
        if pending:
            text, params, on_complete, phoneme_cb = pending
            schedule_once(lambda dt: self.speak(text, params, on_complete, phoneme_cb), 0)

    @property
    def available(self) -> bool:
        """True while the engine is ready or still starting up."""
        self._ensure_initialized()
        return self._state in (AudioEngineState.INITIALIZING, AudioEngineState.READY)

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @property
    def is_ready(self) -> bool:
        self._ensure_initialized()
        return self._state == AudioEngineState.READY
    
    @property
    def state(self) -> AudioEngineState:
        return self._state
    
    def is_speaking(self) -> bool:
        """Check if TTS is currently speaking"""
        self._ensure_initialized()
        if self._tts and self._state == AudioEngineState.READY:
            try:
                return self._tts.isSpeaking()
            except:
                pass
        return False
    
    def speak(self, text: str, params: VoiceParams = None, 
              on_complete: Callable = None, phoneme_cb: Callable = None):
        """
        Speak text using Android TTS.
        
        Args:
            text: Text to speak
            params: Voice parameters
            on_complete: Called when speech completes
            phoneme_cb: Called with phoneme events (for lip sync)
        """
        # Ensure initialized first (lazy init)
        self._ensure_initialized()
        
        if not text or not text.strip():
            if on_complete:
                schedule_once(lambda dt: on_complete(), 0)
            return
        
        if self._state == AudioEngineState.INITIALIZING:
            # The engine is still starting; speak as soon as it is ready.
            previous = self._pending
            self._pending = (text, params, on_complete, phoneme_cb)
            if previous and previous[2]:
                schedule_once(lambda dt, cb=previous[2]: cb(), 0)
            logger.info("[TTS] Engine starting; speech queued")
            return

        if self._state != AudioEngineState.READY:
            logger.error(f"[TTS] Cannot speak - state is {self._state}")
            if on_complete:
                schedule_once(lambda dt: on_complete(), 0)
            return
        
        params = params or VoiceParams()
        self._current_callback = on_complete
        
        @run_on_ui_thread
        def _speak():
            try:
                # Double-check state before speaking (thread safety)
                if self._state != AudioEngineState.READY or not self._tts:
                    logger.warning("[TTS] Not ready, cannot speak")
                    if on_complete:
                        schedule_once(lambda dt: on_complete(), 0)
                    return
                
                # Apply voice parameters
                self._tts.setPitch(params.to_android_pitch())
                self._tts.setSpeechRate(params.to_android_rate())
                
                # Create utterance ID
                self._utterance_count += 1
                utterance_id = f"tts_{self._utterance_count}_{int(time.time())}"

                if params.mix and self._start_mix(text, params, utterance_id, phoneme_cb):
                    return
                
                # Build parameters bundle. The keys are the literal values of
                # TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID / KEY_PARAM_VOLUME;
                # PyJNIus cannot reach the nested Engine class as an attribute.
                bundle = Bundle()
                bundle.putString("utteranceId", utterance_id)
                bundle.putFloat("volume", 1.0)
                
                # Speak with QUEUE_FLUSH (0) to interrupt any current speech
                result = self._tts.speak(JavaString(text), 0, bundle, utterance_id)
                
                if result < 0:
                    logger.error("[TTS] speak() returned error")
                    self._current_callback = None
                    if on_complete:
                        schedule_once(lambda dt: on_complete(), 0)
                    return
                
                logger.info(f"[TTS] Speaking: {text[:60]}...")
                self._watch_until_done(text)
                
                # Simulate phoneme events for lip sync
                if phoneme_cb:
                    self._simulate_phonemes(text, phoneme_cb)
                    
            except Exception as e:
                logger.error(f"[TTS] Speak error: {e}")
                self._current_callback = None
                if on_complete:
                    schedule_once(lambda dt: on_complete(), 0)
        
        _speak()
    
    # ------------------------------------------------------------------ mix chain
    def _cache_dir(self) -> Optional[str]:
        try:
            return str(PythonActivity.mActivity.getCacheDir().getAbsolutePath())
        except Exception:
            return None

    def _start_mix(self, text, params, utterance_id, phoneme_cb) -> bool:
        """Have the phone write the line to a file, to shape it with the mix chain.
        False if that can't start, and the line is spoken plainly."""
        folder = self._cache_dir()
        if not folder:
            return False
        try:
            File = autoclass("java.io.File")
            src = os.path.join(folder, f"agora_line_{utterance_id}.wav")
            dst = os.path.join(folder, f"agora_mixed_{utterance_id}.wav")
            bundle = Bundle()
            bundle.putString("utteranceId", utterance_id)
            job = {"id": utterance_id, "text": text, "params": params, "src": src,
                   "dst": dst, "phoneme_cb": phoneme_cb, "started": time.time()}
            self._mix_job = job
            result = self._tts.synthesizeToFile(JavaString(text), bundle, File(src), utterance_id)
            if result < 0:
                self._mix_job = None
                return False
        except Exception as e:
            logger.warning(f"[TTS] Mix chain could not start: {e}")
            self._mix_job = None
            return False
        limit = 5.0 + len(text) * 0.15

        def watchdog(dt=None):
            if self._mix_job is job and not job.get("written"):
                logger.warning("[TTS] Line file not written in time; speaking plainly")
                self._mix_fallback(job)
        schedule_once(watchdog, limit)
        return True

    def _mix_written(self, job):
        """The phone wrote the line; shape it off the main thread, then play it."""
        if self._mix_job is not job or job.get("written"):
            return
        job["written"] = True

        def work():
            try:
                from .agora_voice_lab import mix_file
                job["seconds"] = mix_file(job["src"], job["dst"], job["params"].mix)
                schedule_once(lambda dt: self._play_mixed(job), 0)
            except Exception as e:
                logger.warning(f"[TTS] Mix chain failed, speaking plainly: {e}")
                schedule_once(lambda dt: self._mix_fallback(job), 0)
        threading.Thread(target=work, daemon=True).start()

    def _play_mixed(self, job):
        if self._mix_job is not job:
            self._drop_files(job)
            return
        try:
            MediaPlayer = autoclass("android.media.MediaPlayer")
            self._release_player()
            player = MediaPlayer()
            try:
                AudioAttributes = autoclass("android.media.AudioAttributes")
                Builder = autoclass("android.media.AudioAttributes$Builder")
                player.setAudioAttributes(Builder()
                                          .setUsage(AudioAttributes.USAGE_MEDIA)
                                          .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                          .build())
            except Exception:
                pass
            player.setDataSource(job["dst"])
            player.prepare()
            player.start()
            self._player = player
        except Exception as e:
            logger.warning(f"[TTS] Could not play the mixed line: {e}")
            self._mix_fallback(job)
            return
        self.mixed_lines += 1
        logger.info(f"[TTS] Speaking (mixed): {job['text'][:60]}...")
        if job.get("phoneme_cb"):
            self._simulate_phonemes(job["text"], job["phoneme_cb"])
        limit = time.time() + float(job.get("seconds", 5.0)) + 2.0

        def check(dt=None):
            if self._mix_job is not job:
                return
            playing = False
            try:
                playing = bool(self._player.isPlaying()) if self._player is not None else False
            except Exception:
                pass
            if playing and time.time() < limit:
                schedule_once(check, 0.2)
                return
            self._mix_job = None
            self._release_player()
            self._drop_files(job)
            self._finish_utterance()
        schedule_once(check, 0.3)

    def _mix_fallback(self, job):
        """Say the line plainly after the mix chain failed; the callback still runs once."""
        self.mix_fallbacks += 1
        self._drop_files(job)
        if self._mix_job is not job:
            return
        self._mix_job = None
        callback, self._current_callback = self._current_callback, None
        self.speak(job["text"], replace(job["params"], mix=None), on_complete=callback,
                   phoneme_cb=job.get("phoneme_cb"))

    def _release_player(self):
        player, self._player = self._player, None
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
            try:
                player.release()
            except Exception:
                pass

    @staticmethod
    def _drop_files(job):
        """The line files are its own synthetic speech; none are kept."""
        for key in ("src", "dst"):
            try:
                if job.get(key) and os.path.exists(job[key]):
                    os.remove(job[key])
            except Exception:
                pass

    def _simulate_phonemes(self, text: str, callback: Callable):
        """Simulate phoneme events for lip sync visualization"""
        try:
            words = text.split()
            if not words:
                return
            
            # Estimate timing - cap to avoid excessive callbacks
            estimated_duration = min(len(text) * 0.06, 10.0)  # Max 10 seconds
            interval = max(0.05, estimated_duration / len(words))  # Min 50ms interval
            
            def emit(idx):
                try:
                    if idx < len(words):
                        word = words[idx]
                        # Use first letter as phoneme approximation
                        phoneme = word[0].lower() if word else 'a'
                        try:
                            callback(phoneme)
                        except:
                            pass
                        # Schedule next
                        schedule_once(lambda dt: emit(idx + 1), interval)
                except:
                    pass
            
            schedule_once(lambda dt: emit(0), 0.1)
        except:
            pass
    
    def stop(self):
        """Stop current speech"""
        self._ensure_initialized()
        if self._tts and self._state == AudioEngineState.READY:
            @run_on_ui_thread
            def _stop():
                try:
                    self._tts.stop()
                except Exception as e:
                    logger.error(f"[TTS] Stop error: {e}")
                self._mix_job = None
                self._release_player()
            _stop()
        self._current_callback = None
        self._watch_token += 1
        self._pending = None
    
    def shutdown(self):
        """Shutdown TTS engine"""
        self._ensure_initialized()
        self.stop()
        if self._tts:
            @run_on_ui_thread
            def _shutdown():
                try:
                    self._tts.shutdown()
                    logger.info("[TTS] Shutdown complete")
                except Exception as e:
                    logger.error(f"[TTS] Shutdown error: {e}")
            _shutdown()


# ============================================================================
# ANDROID SPEECH RECOGNITION
# ============================================================================

FEED_MIN_API = 33            # Android 13: the recognizer can take our own audio
FEED_KEEP_SECONDS = 10.0     # sound kept for one utterance (memory only)
FEED_LOUD_RMS = 0.03         # loud enough to be someone talking
FEED_MISSES_BEFORE_FALLBACK = 3
# Sir's log (Dec 14): "It only catches parts of what I say sometimes." The recognizer
# restarts after every result and every quiet timeout, and the microphone was let go
# each time Agora spoke, so the first words said in those gaps went nowhere. Common
# practice in voice assistants is a short pre-roll: keep the last moment of sound while
# no recognizer session is open and hand it over first when the next one opens.
FEED_PREROLL_SECONDS = 1.2   # sound kept between recognizer sessions, handed over first
FEED_HOLD_SECONDS = 45.0     # a paused recorder lets go of the mic after this long


def pcm16_rms(data) -> float:
    """Loudness (0..1) of a chunk of PCM16 bytes."""
    count = len(data) // 2
    if not count:
        return 0.0
    try:
        import numpy as np
        values = np.frombuffer(bytes(data[:count * 2]), dtype="<i2").astype("float64") / 32768.0
        return float(np.sqrt(np.mean(values * values)))
    except ImportError:
        import struct
        values = struct.unpack("<%dh" % count, bytes(data[:count * 2]))
        return (sum(v * v for v in values) / count) ** 0.5 / 32768.0


class SpeechAudioFeed:
    """Agora records the microphone itself and passes the sound on.

    The phone's recognizer normally holds the microphone and gives back
    only words. From Android 13 it can listen to audio an app hands it
    instead, so Agora records, gives the recognizer the same sound through
    a pipe, and keeps the sound of what was just said (in memory, a few
    seconds at most) to read the voice: pitch, tone and who is talking.

    If the recognizer does not take the handed audio (it keeps missing
    speech Agora clearly heard, or refuses to start), the feed switches
    itself off and the recognizer uses the microphone as before.
    """

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.failed = False
        self.failed_why = ""        # why it switched off, for the exported log
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._out = None
        self._write_pfd = None
        self._read_pfd = None
        self._session = bytearray()
        self._loud_seconds = 0.0
        self._misses = 0
        self._setup_errors = 0
        self.sessions_with_results = 0
        # Between sessions: the last moment of sound (pre-roll), and what is waiting to
        # be written first into the next session's pipe.
        self._gap = bytearray()
        self._preroll = b""
        # Paused while Agora talks: the recorder keeps running (no restart delay after
        # it speaks) but its sound is dropped, so Agora never hears its own voice.
        self.muted = False
        self._muted_at = 0.0

    @staticmethod
    def supported() -> bool:
        if not (IS_ANDROID and JNIUS_AVAILABLE):
            return False
        try:
            from jnius import autoclass
            return int(autoclass("android.os.Build$VERSION").SDK_INT) >= FEED_MIN_API
        except Exception:
            return False

    @property
    def usable(self) -> bool:
        return not self.failed and self.supported()

    # -- one recognizer session ------------------------------------------
    def new_session(self):
        """A fresh pipe for the next recognizer session; returns its read end."""
        from jnius import autoclass
        PFD = autoclass("android.os.ParcelFileDescriptor")
        Stream = autoclass("android.os.ParcelFileDescriptor$AutoCloseOutputStream")
        read_end, write_end = PFD.createPipe()
        with self._lock:
            self._close_session_locked()
            self._read_pfd = read_end
            self._write_pfd = write_end
            self._open_session_locked(Stream(write_end))
        self._ensure_recording()
        return read_end

    def _open_session_locked(self, out):
        """Point the recording at a new session; what was heard since the last one
        closed (up to FEED_PREROLL_SECONDS) goes into it first."""
        self._out = out
        self.muted = False
        self._preroll = bytes(self._gap)
        self._gap = bytearray()
        self._session = bytearray(self._preroll)
        self._loud_seconds = 0.0

    def _take_chunk(self, data: bytes, loud: bool):
        """One chunk from the microphone: returns (stream, bytes to write to it), or
        (None, b"") when there is nowhere to write. Called with the lock held."""
        if self.muted:
            return None, b""
        out = self._out
        if out is None:
            self._gap.extend(data)
            limit = int(FEED_PREROLL_SECONDS * self.sample_rate) * 2
            if len(self._gap) > limit:
                del self._gap[:len(self._gap) - limit]
            return None, b""
        keep = int(FEED_KEEP_SECONDS * self.sample_rate) * 2
        self._session.extend(data)
        if len(self._session) > keep:
            del self._session[:len(self._session) - keep]
        if loud:
            self._loud_seconds += len(data) / 2.0 / self.sample_rate
        pre, self._preroll = self._preroll, b""
        return out, bytearray(pre) + data

    def pause(self):
        """Agora is about to talk: close the session and drop sound from now on, but
        keep the recorder running so listening comes back without a gap."""
        with self._lock:
            self._close_session_locked()
            self.muted = True
            self._muted_at = time.time()
            self._gap = bytearray()
            self._preroll = b""

    def _close_session_locked(self):
        out, self._out = self._out, None
        if out is not None:
            try:
                out.close()
            except Exception:
                pass
        self._write_pfd = None
        read_end, self._read_pfd = self._read_pfd, None
        if read_end is not None:
            try:
                read_end.close()
            except Exception:
                pass

    def take_session(self) -> Optional[bytes]:
        """The sound of the session just finished (then forgotten)."""
        with self._lock:
            data, self._session = bytes(self._session), bytearray()
        return data or None

    # -- deciding whether the recognizer takes our audio -------------------
    def note_result(self):
        self._misses = 0
        self._setup_errors = 0
        self.sessions_with_results += 1

    def note_quiet(self) -> bool:
        """The recognizer heard nobody. If Agora clearly heard talking, that
        is a miss; after a few misses the feed switches off. Returns True
        when it just switched off."""
        if self._loud_seconds >= 0.6:
            self._misses += 1
        if self._misses >= FEED_MISSES_BEFORE_FALLBACK:
            self.fail("the recognizer kept missing speech it was handed")
            return True
        return False

    def note_error(self) -> bool:
        """A non-quiet error before the feed ever worked."""
        if self.sessions_with_results:
            return False
        self._setup_errors += 1
        if self._setup_errors >= 2:
            self.fail("the recognizer would not take handed audio")
            return True
        return False

    def fail(self, why: str):
        logger.warning(f"[SPEECH] Own-audio feed off ({why}); using the microphone directly")
        self.failed = True
        self.failed_why = self.failed_why or why
        self.stop()

    # -- recording -------------------------------------------------------
    def _ensure_recording(self):
        if self._running:
            return
        old = self._thread
        if old is not None and old.is_alive():
            # The last recording lets go of the microphone after one read.
            old.join(timeout=0.6)
            if old.is_alive():
                return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        with self._lock:
            self._close_session_locked()
            self.muted = False
            self._gap = bytearray()
            self._preroll = b""

    def _run(self):
        recorder = None
        try:
            from jnius import autoclass
            AudioRecord = autoclass("android.media.AudioRecord")
            AudioFormat = autoclass("android.media.AudioFormat")
            Source = autoclass("android.media.MediaRecorder$AudioSource")
            ByteBuffer = autoclass("java.nio.ByteBuffer")
            rate = self.sample_rate
            minimum = AudioRecord.getMinBufferSize(
                rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            chunk = max(int(minimum), 3200)
            chunk += chunk % 2
            recorder = AudioRecord(Source.VOICE_RECOGNITION, rate,
                                   AudioFormat.CHANNEL_IN_MONO,
                                   AudioFormat.ENCODING_PCM_16BIT, chunk * 4)
            if recorder.getState() != AudioRecord.STATE_INITIALIZED:
                raise RuntimeError("microphone unavailable")
            recorder.startRecording()
            buffer = ByteBuffer.allocateDirect(chunk)
            while self._running:
                buffer.clear()
                amount = int(recorder.read(buffer, chunk, AudioRecord.READ_BLOCKING))
                if amount <= 0:
                    raise RuntimeError(f"microphone stopped ({amount})")
                if self.muted and time.time() - self._muted_at > FEED_HOLD_SECONDS:
                    break        # paused a long while: let go of the microphone
                buffer.position(0)
                data = bytearray(amount)
                buffer.get(data, 0, amount)
                loud = pcm16_rms(data) >= FEED_LOUD_RMS
                with self._lock:
                    out, payload = self._take_chunk(data, loud)
                if out is not None and payload:
                    try:
                        out.write(payload, 0, len(payload))
                        out.flush()
                    except Exception:
                        # The recognizer finished with this session's pipe.
                        with self._lock:
                            if self._out is out:
                                self._out = None
        except Exception as e:
            logger.warning(f"[SPEECH] Own-audio recording stopped: {e}")
            if not self.sessions_with_results:
                self.failed = True
                self.failed_why = self.failed_why or f"its own recording stopped: {e}"
        finally:
            self._running = False
            if recorder is not None:
                try:
                    recorder.stop()
                except Exception:
                    pass
                try:
                    recorder.release()
                except Exception:
                    pass
            try:
                from jnius import detach
                detach()
            except Exception:
                pass


class AndroidSpeechEngine:
    """
    Native Android Speech Recognition.
    Continuous listening with callbacks to Runtime.
    """
    
    def __init__(self, language: str = "en-US"):
        self.language = language
        self._state = AudioEngineState.UNINITIALIZED
        self._recognizer = None
        self._listener = None
        self._activity = None
        self._init_started = False
        
        # Callbacks - these route to Runtime
        self.on_result: Optional[Callable[[str], None]] = None
        self.on_partial: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[int], None]] = None
        self.on_ready: Optional[Callable[[], None]] = None

        # Loudness and pace of what the owner says (from RMS levels).
        self.meter = UtteranceMeter()
        self.last_prosody = None
        
        # Control flags
        self._continuous = False
        self._should_listen = False
        self._is_starting = False

        # Agora's own recording handed to the recognizer (Android 13+), so
        # the sound of what was said can be read for the voice.
        self.feed = SpeechAudioFeed()
        self._feed_session = False
        self.last_utterance_pcm = None
        self._last_partial = ""     # this session's latest partial result
        
        # Error tracking
        self._consecutive_errors = 0
        self._max_consecutive_errors = 5
        self._last_error: Optional[str] = None
        # A start asked for while the recognizer is still being created
        self._start_when_ready = False
        
        # Lazy initialization - don't init until needed
        # This allows permissions to be granted first
        if not IS_ANDROID or not JNIUS_AVAILABLE:
            self._state = AudioEngineState.ERROR
            logger.error("[SPEECH] Not on Android or JNIUS unavailable - Recognition DISABLED")
    
    def _ensure_initialized(self):
        """Lazy initialization - called before any speech operation"""
        if self._state == AudioEngineState.UNINITIALIZED and not self._init_started:
            if IS_ANDROID and JNIUS_AVAILABLE:
                self._initialize()
            else:
                self._state = AudioEngineState.ERROR
    
    def _initialize(self):
        """Initialize speech recognizer"""
        self._init_started = True
        self._state = AudioEngineState.INITIALIZING
        
        @run_on_ui_thread
        def _create():
            try:
                self._activity = PythonActivity.mActivity
                
                if not SpeechRecognizer.isRecognitionAvailable(self._activity):
                    self._state = AudioEngineState.ERROR
                    self._last_error = ("No speech recognition service on this phone. "
                                        "Install or enable Speech Recognition and "
                                        "Synthesis from Google.")
                    logger.error("[SPEECH] Recognition not available on this device")
                    return
                
                self._recognizer = SpeechRecognizer.createSpeechRecognizer(self._activity)
                self._setup_listener()
                self._state = AudioEngineState.READY
                logger.info("[SPEECH] Recognizer ready")
                if self._start_when_ready:
                    self._start_when_ready = False
                    self._start_internal()
                
            except Exception as e:
                self._state = AudioEngineState.ERROR
                self._last_error = f"Speech recognizer could not start: {e}"
                logger.error(f"[SPEECH] Init error: {e}")
        
        _create()
    
    def _setup_listener(self):
        """Set up recognition listener"""
        engine = self
        
        class RecognitionListener(PythonJavaClass):
            __javainterfaces__ = ['android/speech/RecognitionListener']
            __javacontext__ = 'app'
            
            @java_method('(Landroid/os/Bundle;)V')
            def onReadyForSpeech(self, params):
                logger.debug("[SPEECH] Ready for speech")
                if engine.on_ready:
                    schedule_once(lambda dt: engine.on_ready(), 0)
            
            @java_method('()V')
            def onBeginningOfSpeech(self):
                logger.debug("[SPEECH] Speech began")
                engine._consecutive_errors = 0  # Reset error count on success
                engine.meter.begin()
            
            @java_method('(F)V')
            def onRmsChanged(self, rmsdB):
                engine.meter.level(rmsdB)
            
            @java_method('([B)V')
            def onBufferReceived(self, buffer):
                pass
            
            @java_method('()V')
            def onEndOfSpeech(self):
                logger.debug("[SPEECH] Speech ended")
                engine.meter.end()
            
            @java_method('(I)V')
            def onError(self, error):
                engine._on_error(error)
            
            @java_method('(Landroid/os/Bundle;)V')
            def onResults(self, results):
                engine._on_results(results)
            
            @java_method('(Landroid/os/Bundle;)V')
            def onPartialResults(self, partial):
                engine._on_partial(partial)
            
            @java_method('(ILandroid/os/Bundle;)V')
            def onEvent(self, event_type, params):
                pass
        
        self._listener = RecognitionListener()
        self._recognizer.setRecognitionListener(self._listener)
    
    def _on_error(self, error_code: int):
        """Handle recognition error"""
        error_names = {
            1: "NETWORK_TIMEOUT",
            2: "NETWORK", 
            3: "AUDIO",
            4: "SERVER",
            5: "CLIENT",
            6: "SPEECH_TIMEOUT",
            7: "NO_MATCH",
            8: "RECOGNIZER_BUSY",
            9: "INSUFFICIENT_PERMISSIONS"
        }
        error_name = error_names.get(error_code, f"UNKNOWN({error_code})")
        logger.warning(f"[SPEECH] Error: {error_name}")
        if self._state == AudioEngineState.LISTENING:
            self._state = AudioEngineState.READY
        if error_code == 9:
            self._last_error = "Microphone permission is off for Agora AI"
        elif error_code == 3:
            self._last_error = "The microphone is in use by another app"
        
        # Words the recognizer showed as partial results, then dropped with a quiet
        # timeout or no-match, were still said: hand them on as what was heard.
        last = getattr(self, "_last_partial", "") or ""
        salvaged = last.strip() if error_code in QUIET_ERRORS else ""
        self._last_partial = ""
        if salvaged:
            logger.info(f"[SPEECH] Kept the partial result: {salvaged}")
            prosody = self.meter.finish(salvaged)
            pcm = None
            if self._feed_session:
                self.feed.note_result()
                pcm = self.feed.take_session()
            self._consecutive_errors = 0
            if self.on_result:
                schedule_once(lambda dt, t=salvaged, p=prosody, a=pcm:
                              self._deliver_result(t, p, a), 0)
            if self._continuous and self._should_listen:
                schedule_once(lambda dt: self._start_internal(), RESTART_AFTER_RESULT)
            return

        if self._feed_session:
            if error_code in QUIET_ERRORS:
                self.feed.note_quiet()
            elif error_code not in (3, 9):
                self.feed.note_error()
            self.feed.take_session()

        if self.on_error:
            schedule_once(lambda dt: self.on_error(error_code), 0)
        
        # Auto-restart if continuous (unless critical error). A timeout
        # with nobody talking is a quiet room, not a failure, so it does
        # not count toward giving up.
        if error_code not in QUIET_ERRORS:
            self._consecutive_errors += 1
        if self._continuous and self._should_listen:
            if error_code not in [3, 9]:  # Not AUDIO or PERMISSIONS
                if self._consecutive_errors < self._max_consecutive_errors:
                    delay = min(1.0, 0.2 * max(1, self._consecutive_errors))
                    schedule_once(lambda dt: self._start_internal(), delay)
                else:
                    logger.error("[SPEECH] Too many consecutive errors, stopping")
                    self._should_listen = False
    
    def _on_results(self, results):
        """Handle final recognition results"""
        try:
            key = SpeechRecognizer.RESULTS_RECOGNITION
            matches = results.getStringArrayList(key)
            
            if matches and matches.size() > 0:
                text = fuller_text(str(matches.get(0) or ""),
                                   getattr(self, "_last_partial", "") or "")
                self._last_partial = ""
                logger.info(f"[SPEECH] Result: {text}")
                prosody = self.meter.finish(text)
                pcm = None
                if self._feed_session:
                    self.feed.note_result()
                    pcm = self.feed.take_session()
                
                if self.on_result:
                    schedule_once(lambda dt, t=text, p=prosody, a=pcm:
                                  self._deliver_result(t, p, a), 0)
            
            # Restart if continuous (soon: words said in the gap are kept by the feed's
            # pre-roll, but a long gap still loses them where there is no feed)
            if self._continuous and self._should_listen:
                schedule_once(lambda dt: self._start_internal(), RESTART_AFTER_RESULT)
                
        except Exception as e:
            logger.error(f"[SPEECH] Results error: {e}")
    
    def _deliver_result(self, text, prosody, pcm=None):
        """Hand a result on with the loudness and pace it was said with."""
        self.last_prosody = prosody
        self.last_utterance_pcm = pcm
        if self.on_result:
            self.on_result(text)

    def _on_partial(self, partial):
        """Handle partial results"""
        try:
            key = SpeechRecognizer.RESULTS_RECOGNITION
            matches = partial.getStringArrayList(key)
            
            if matches and matches.size() > 0:
                text = matches.get(0)
                if text:
                    self._last_partial = str(text)
                if self.on_partial:
                    schedule_once(lambda dt, t=text: self.on_partial(t), 0)
        except:
            pass
    
    def _start_internal(self):
        """Internal start listening (must be on UI thread)"""
        if not self._recognizer or not self._activity:
            return
        
        if self._is_starting:
            return
        if not self._should_listen:
            # A restart scheduled after a result or error must not reopen
            # the mic once listening was stopped (for example while the
            # AI is talking), or the AI hears its own voice.
            return
        
        self._is_starting = True
        
        @run_on_ui_thread
        def _listen():
            try:
                if not self._should_listen:
                    self._is_starting = False
                    return
                # Cancel any pending operation
                self._recognizer.cancel()
                self._last_partial = ""
                
                # Build recognition intent
                intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                intent.putExtra(
                    RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                    RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
                )
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, self.language)
                intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3)
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, True)
                
                # Longer silence detection for natural speech
                intent.putExtra(
                    RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 
                    2500
                )
                intent.putExtra(
                    RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS,
                    2000
                )

                # Android 13+: hand the recognizer Agora's own recording,
                # so the sound of what is said can be read for the voice.
                self._feed_session = False
                if self.feed.usable:
                    try:
                        AudioFormat = autoclass("android.media.AudioFormat")
                        source = self.feed.new_session()
                        intent.putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, source)
                        intent.putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
                        intent.putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING,
                                        AudioFormat.ENCODING_PCM_16BIT)
                        intent.putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE,
                                        self.feed.sample_rate)
                        self._feed_session = True
                    except Exception as e:
                        self.feed.fail(f"could not hand audio: {e}")
                elif self.feed.failed:
                    self.feed.stop()
                
                self._recognizer.startListening(intent)
                self._state = AudioEngineState.LISTENING
                self._is_starting = False
                logger.debug("[SPEECH] Listening started")
                
            except Exception as e:
                logger.error(f"[SPEECH] Start error: {e}")
                self._last_error = f"Listening could not start: {e}"
                self._is_starting = False
        
        try:
            _listen()
        except Exception as e:
            logger.error(f"[SPEECH] Start dispatch error: {e}")
            self._is_starting = False
    
    @property
    def is_ready(self) -> bool:
        self._ensure_initialized()
        return self._state in [AudioEngineState.READY, AudioEngineState.LISTENING]

    @property
    def available(self) -> bool:
        """True while the recognizer is usable or still being created."""
        self._ensure_initialized()
        return self._state in (AudioEngineState.INITIALIZING,
                               AudioEngineState.READY,
                               AudioEngineState.LISTENING)

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error
    
    def start(self, continuous: bool = True) -> bool:
        """
        Start listening for speech.
        
        Args:
            continuous: If True, automatically restart after each result
        Returns:
            True when listening has started or will start as soon as the
            recognizer finishes being created; False when it cannot.
        """
        # Ensure initialized first (lazy init)
        self._ensure_initialized()

        if not self.available:
            logger.warning(f"[SPEECH] Cannot start - not ready (state: {self._state})")
            return False
        
        self._continuous = continuous
        self._should_listen = True
        self._consecutive_errors = 0
        self._last_error = None
        if self._state == AudioEngineState.INITIALIZING:
            self._start_when_ready = True
            logger.info("[SPEECH] Recognizer starting; will listen when ready")
            return True
        self._start_internal()
        logger.info(f"[SPEECH] Started (continuous={continuous})")
        return True
    
    def stop(self, discard: bool = False, keep_mic: bool = False):
        """Stop listening.

        discard=True drops whatever was being heard (used before the AI
        speaks); otherwise the recognizer finishes the words in progress.
        keep_mic=True (while Agora talks) keeps Agora's own recording running
        but drops its sound, so listening resumes without a gap; otherwise the
        microphone is let go (the app going to the background, listening to
        the room).
        """
        self._should_listen = False
        self._continuous = False
        self._start_when_ready = False
        if keep_mic and self.feed.usable:
            self.feed.pause()
        else:
            self.feed.stop()
        self._feed_session = False
        
        if self._recognizer:
            @run_on_ui_thread
            def _stop():
                try:
                    if discard:
                        self._recognizer.cancel()
                    else:
                        self._recognizer.stopListening()
                    self._state = AudioEngineState.READY
                    logger.info("[SPEECH] Stopped")
                except Exception as e:
                    logger.error(f"[SPEECH] Stop error: {e}")
            _stop()
    
    def shutdown(self):
        """Shutdown recognizer"""
        self.stop()
        if self._recognizer:
            @run_on_ui_thread
            def _shutdown():
                try:
                    self._recognizer.cancel()
                    self._recognizer.destroy()
                    logger.info("[SPEECH] Shutdown complete")
                except Exception as e:
                    logger.error(f"[SPEECH] Shutdown error: {e}")
            _shutdown()


# ============================================================================
# UNIFIED AUDIO ENGINE (Owned by Runtime)
# ============================================================================

class AudioEngine:
    """
    Unified audio controller for Android.
    
    This class is owned by OfflineAIRuntime and provides coordinated
    control of TTS and Speech Recognition.
    
    NO direct interaction with AI core - all commands come from Runtime.
    """
    
    def __init__(self, language: str = "en-US"):
        self.language = language
        
        # Subsystems
        self.tts = AndroidTTSEngine(language)
        self.recognizer = AndroidSpeechEngine(language)
        
        # State tracking
        self._listening_active = False
        self._tts_active = False
        self.echo_guard = EchoGuard()
        # Loudness and pace of the last heard line, when measured.
        self.last_prosody = None
        
        # Runtime callbacks
        self.on_speech_result: Optional[Callable[[str], None]] = None
        self.on_speaking_complete: Optional[Callable[[], None]] = None
        
        # Called when the recognizer timed out with nobody talking.
        self.on_quiet: Optional[Callable[[], None]] = None
        self._room_break = False

        # Wire recognizer to forward to runtime
        self.recognizer.on_result = self._handle_speech_result
        self.recognizer.on_partial = self._handle_partial_result
        self.recognizer.on_error = self._handle_recognizer_error
        
        logger.info(f"[AUDIO_ENGINE] Initialized (Android={IS_ANDROID}, JNIUS={JNIUS_AVAILABLE})")
    
    @property
    def is_ready(self) -> bool:
        """Check if both subsystems are ready"""
        return self.tts.is_ready and self.recognizer.is_ready

    @property
    def can_speak(self) -> bool:
        """Speech output works (or is starting) without needing the mic."""
        return self.tts.available

    @property
    def can_listen(self) -> bool:
        """Recognition works (or is starting) without needing the voice."""
        return self.recognizer.available

    @property
    def listen_problem(self) -> Optional[str]:
        return self.recognizer.last_error

    @property
    def speak_problem(self) -> Optional[str]:
        return self.tts.last_error

    def choose_voice(self, timbre: float):
        """Speak with the phone voice this companion's birth timbre selects."""
        self.tts.choose_voice(timbre)

    def choose_voice_name(self, name):
        """Speak with an installed phone voice by name, or None for the birth pick."""
        self.tts.choose_voice_name(name)

    def voice_names(self):
        """Installed offline phone voices for this language."""
        return self.tts.voice_names()

    def voice_status(self):
        """Counts for the exported log: lines through the mix chain and fallbacks."""
        return {"voice": self.tts.voice_name, "mixed_lines": self.tts.mixed_lines,
                "mix_fallbacks": self.tts.mix_fallbacks}

    def take_utterance_pcm(self) -> Optional[bytes]:
        """The sound of the line just heard (Android 13+), then forgotten."""
        pcm, self.recognizer.last_utterance_pcm = self.recognizer.last_utterance_pcm, None
        return pcm

    def warm_up(self):
        """Start creating both Android engines ahead of first use."""
        _ = self.tts.available
        _ = self.recognizer.available
    
    def capture_name_pcm(self, duration_seconds: float = 1.8,
                         sample_rate: int = 16000) -> bytes:
        """Capture genuine PCM16 from Android, without a second audio engine.

        Run on a worker thread only. No audio files or text-derived
        acoustic signatures are created.
        """
        if not (IS_ANDROID and JNIUS_AVAILABLE):
            raise RuntimeError("Microphone capture requires Android audio support")
        if not 0.4 <= duration_seconds <= 3.0:
            raise ValueError("Enrollment recordings must be 0.4–3 seconds")
        self.stop_listening()
        return self.capture_pcm(duration_seconds, sample_rate)

    def capture_pcm(self, duration_seconds: float, sample_rate: int = 16000) -> bytes:
        """Record mono PCM16 for a few seconds; returns the bytes, saves nothing.

        Run on a worker thread only, with the recognizer stopped. Android
        AudioRecord's ByteBuffer overload avoids a nonexistent
        `jnius.jarray` helper.
        """
        if not (IS_ANDROID and JNIUS_AVAILABLE):
            raise RuntimeError("Microphone capture requires Android audio support")
        if not 0.4 <= duration_seconds <= 5.0:
            raise ValueError("Recordings must be 0.4–5 seconds")
        from jnius import autoclass
        AudioRecord = autoclass("android.media.AudioRecord")
        AudioFormat = autoclass("android.media.AudioFormat")
        Source = autoclass("android.media.MediaRecorder$AudioSource")
        ByteBuffer = autoclass("java.nio.ByteBuffer")
        minimum = AudioRecord.getMinBufferSize(
            sample_rate, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT)
        if minimum <= 0:
            raise RuntimeError("This microphone cannot capture 16-bit PCM at 16 kHz")
        chunk_size = max(int(minimum), 4096)
        if chunk_size % 2:
            chunk_size += 1
        recorder = AudioRecord(
            Source.MIC, sample_rate, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, chunk_size * 2)
        if recorder.getState() != AudioRecord.STATE_INITIALIZED:
            recorder.release()
            raise RuntimeError("Microphone unavailable or audio permission denied")
        wanted = int(sample_rate * duration_seconds) * 2
        collected = bytearray()
        buffer = ByteBuffer.allocateDirect(chunk_size)
        try:
            recorder.startRecording()
            if recorder.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING:
                raise RuntimeError("Android could not start the microphone")
            while len(collected) < wanted:
                remaining = wanted - len(collected)
                count = min(chunk_size, remaining)
                buffer.clear()
                # A direct ByteBuffer selects AudioRecord.read(ByteBuffer,int,int).
                # The ByteBuffer position is not advanced by Android's read.
                amount = int(recorder.read(buffer, count, AudioRecord.READ_BLOCKING))
                if amount <= 0:
                    raise RuntimeError(f"Microphone stopped while recording ({amount})")
                buffer.position(0)
                data = bytearray(amount)
                # PyJNIus copies mutated Java byte[] values into bytearray.
                buffer.get(data, 0, amount)
                collected.extend(data)
        finally:
            try:
                recorder.stop()
            except Exception:
                pass
            recorder.release()
        return bytes(collected)

    def _handle_recognizer_error(self, error_code: int):
        """Pass on quiet timeouts, so the runtime knows nobody is talking."""
        if error_code in QUIET_ERRORS and self.on_quiet and not self._room_break:
            try:
                self.on_quiet()
            except Exception as e:
                logger.debug(f"[AUDIO_ENGINE] Quiet handler error: {e}")

    def listen_to_room(self, seconds: float, on_done: Callable[[Optional[bytes]], None],
                       sample_rate: int = 16000) -> bool:
        """Pause talk recognition, record the room for a moment, then resume.

        on_done(pcm_bytes or None) runs on the main thread after listening
        for talk has started again. Returns False if it cannot start now.
        """
        if self._room_break or self.is_speaking():
            return False
        if not (IS_ANDROID and JNIUS_AVAILABLE):
            return False
        was_listening = self._listening_active
        self._room_break = True
        self.stop_listening(discard=True)

        def work():
            data = None
            for attempt in range(2):
                # Give the recognizer a moment to let go of the microphone.
                time.sleep(0.35 + 0.5 * attempt)
                try:
                    data = self.capture_pcm(seconds, sample_rate)
                    break
                except Exception as e:
                    logger.info(f"[AUDIO_ENGINE] Room listening try {attempt + 1} failed: {e}")

            def back(dt=None):
                self._room_break = False
                if was_listening and not self.is_speaking():
                    self.start_listening()
                try:
                    on_done(data)
                except Exception as e:
                    logger.warning(f"[AUDIO_ENGINE] Room sound handler error: {e}")
            schedule_once(back, 0)

        threading.Thread(target=work, daemon=True).start()
        return True

    # ========================================================================
    # SPEECH RECOGNITION CONTROL (Called by Runtime only)
    # ========================================================================
    
    def start_listening(self, continuous: bool = True):
        """Start listening - ONLY Runtime calls this"""
        if not self.recognizer.available:
            logger.error("[AUDIO_ENGINE] Cannot listen - recognizer not available")
            return False
        
        started = bool(self.recognizer.start(continuous=continuous))
        self._listening_active = started
        return started
    
    def stop_listening(self, discard: bool = False, keep_mic: bool = False):
        """Stop listening - ONLY Runtime calls this. keep_mic: see AndroidSpeechEngine.stop."""
        self._listening_active = False
        try:
            self.recognizer.stop(discard=discard, keep_mic=keep_mic)
        except TypeError:
            self.recognizer.stop(discard=discard)
    
    def _handle_speech_result(self, text: str):
        """Forward speech result to Runtime, unless it is the AI's own voice."""
        if self.echo_guard.should_drop(text):
            logger.info(f"[AUDIO_ENGINE] Ignored own voice: {text[:40]}")
            self.last_prosody = None
            return
        self.last_prosody = getattr(self.recognizer, "last_prosody", None)
        if self.on_speech_result:
            self.on_speech_result(text)
    
    def _handle_partial_result(self, text: str):
        """Handle partial result (for wake word pre-detection)"""
        # Could implement early wake detection here
        pass
    
    # ========================================================================
    # TTS CONTROL (Called by Runtime only)
    # ========================================================================
    
    def speak(self, text: str, params: VoiceParams = None, 
              phoneme_cb: Callable = None, on_complete: Callable = None):
        """
        Speak text - ONLY Runtime calls this.
        Automatically pauses recognition while speaking.
        """
        # Pause listening while speaking, dropping anything half-heard
        was_listening = self._listening_active
        if was_listening:
            self.stop_listening(discard=True, keep_mic=True)
        
        self._tts_active = True
        self.echo_guard.started(text)
        
        def _on_complete():
            self._tts_active = False
            self.echo_guard.finished()
            if self.on_speaking_complete:
                self.on_speaking_complete()
            # Call user's callback
            if on_complete:
                on_complete()
            # Resume listening if needed
            if was_listening:
                schedule_once(lambda dt: self.start_listening(), ECHO_TAIL_SECONDS)
        
        self.tts.speak(text, params, on_complete=_on_complete, phoneme_cb=phoneme_cb)
    
    def stop_speaking(self):
        """Stop current speech - ONLY Runtime calls this"""
        self.tts.stop()
        self._tts_active = False
    
    def is_speaking(self) -> bool:
        """Check if TTS is active"""
        return self._tts_active or self.tts.is_speaking()
    
    # ========================================================================
    # LIFECYCLE
    # ========================================================================
    
    def shutdown(self):
        """Shutdown all audio subsystems"""
        logger.info("[AUDIO_ENGINE] Shutting down...")
        self.stop_listening()
        self.stop_speaking()
        self.recognizer.shutdown()
        self.tts.shutdown()
        logger.info("[AUDIO_ENGINE] Shutdown complete")


# ============================================================================
# MOCK IMPLEMENTATION (for desktop testing)
# ============================================================================

class MockAudioEngine:
    """Mock audio engine for non-Android platforms"""
    
    def __init__(self, language: str = "en-US"):
        self.language = language
        self.on_speech_result = None
        self.on_speaking_complete = None
        self._listening = False
        self.last_prosody = None
        self.on_quiet = None
        logger.info("[AUDIO_ENGINE] Using MOCK engine (desktop mode)")

    def listen_to_room(self, seconds, on_done, sample_rate: int = 16000) -> bool:
        return False

    def take_utterance_pcm(self):
        return None
    
    @property
    def is_ready(self) -> bool:
        return True

    can_speak = True
    can_listen = True
    listen_problem = None
    speak_problem = None

    def choose_voice(self, timbre: float):
        self.voice_timbre = timbre
        logger.info(f"[AUDIO_ENGINE] MOCK: Birth voice timbre {timbre}")

    def choose_voice_name(self, name):
        self.voice_choice = name
        logger.info(f"[AUDIO_ENGINE] MOCK: Phone voice {name}")

    def voice_names(self):
        return ["mock-voice-a", "mock-voice-b"]

    def voice_status(self):
        return {"voice": getattr(self, "voice_choice", None), "mixed_lines": 0,
                "mix_fallbacks": 0}

    def warm_up(self):
        pass
    
    def start_listening(self, continuous: bool = True):
        self._listening = True
        logger.info("[AUDIO_ENGINE] MOCK: Started listening")
        return True
    
    def stop_listening(self, discard: bool = False, keep_mic: bool = False):
        self._listening = False
        logger.info("[AUDIO_ENGINE] MOCK: Stopped listening")
    
    def speak(self, text: str, params=None, phoneme_cb=None, on_complete=None):
        logger.info(f"[AUDIO_ENGINE] MOCK: Would speak: {text[:50]}...")
        self.last_params = params
        self.spoken = getattr(self, "spoken", []) + [text]
        def _on_done():
            if self.on_speaking_complete:
                self.on_speaking_complete()
            if on_complete:
                on_complete()
        schedule_once(lambda dt: _on_done(), 0.5)
    
    def stop_speaking(self):
        pass
    
    def is_speaking(self) -> bool:
        return False
    
    def shutdown(self):
        logger.info("[AUDIO_ENGINE] MOCK: Shutdown")


# ============================================================================
# FACTORY
# ============================================================================

def create_audio_engine(language: str = "en-US"):
    """
    Create appropriate audio engine for platform.
    
    On Android: Native Android AudioEngine
    On Desktop: MockAudioEngine (for UI testing)
    """
    if IS_ANDROID and JNIUS_AVAILABLE:
        return AudioEngine(language)
    else:
        return MockAudioEngine(language)
