#!/usr/bin/env python3
"""
Offline AI Runtime Authority
============================

SINGLE AUTHORITY over:
- AI lifecycle (summon/dismiss/consolidate)
- Audio input/output ownership
- Vision/camera capture
- Wake/dismiss phrase detection
- State machine enforcement (BOOT→IDLE→LISTENING→THINKING→SPEAKING)
- UI state signaling
- Expression signal routing:
  * Audio prosody (pitch, tempo, volume) → AI.affect
  * Visual observations (faces, gestures) → AI.affect
  * Phonetic signatures → AI.audio.phonetic_lexemes (evolution)
  * Voice fingerprints → AI.voice_profiles (recognition)
  * Sound classes → AI.audio.sound_concept_memory
  * Turn-taking reactions (interrupt, yield, continue)
  * Emotional mirroring
  * Lip sync coordination
- Intro/first-boot sequence
- Consolidation management
- Introvert/Extrovert mode handling
- Corpus training integration

EVOLUTIONARY SYSTEMS ROUTED THROUGH RUNTIME:
    Language evolution        → AI.language.evo
    Phonetic evolution        → AI.audio.phonetic_lexemes
    Voice template evolution  → AI.audio.voice_templates
    Visual percept evolution  → AI.vision.percept_templates
    Sound concept evolution   → AI.audio.sound_concept_memory

No other module may:
- Start/stop microphone
- Start/stop speech
- Change AI state
- Directly access camera
- Trigger consolidation
- Modify affect state directly
"""

import re
import inspect
import threading
import time
import logging

from .agora_scheduling import schedule_once as _shared_schedule_once
from enum import Enum
from typing import Any, Optional, Callable, Dict, List
from dataclasses import dataclass

# Safe Clock import for both Kivy and non-Kivy environments
try:
    from kivy.clock import Clock
    from kivy.utils import platform
    IS_ANDROID = platform == 'android'
except ImportError:
    Clock = None
    IS_ANDROID = False

# JNIUS detection for Android native features
if IS_ANDROID:
    try:
        from jnius import autoclass
        JNIUS_AVAILABLE = True
    except ImportError:
        JNIUS_AVAILABLE = False
else:
    JNIUS_AVAILABLE = False

# Audio engine
from .offline_ai_audio_engine import create_audio_engine, VoiceParams
from .agora_voice import (ECHO_TAIL_SECONDS, apply_pronunciations,
                          find_pronunciation_lesson, voice_settings)

# Vision capture
from .offline_ai_vision_capture import create_vision_capture, VisionFrame
from .agora_competency import stability_threshold
from .agora_hearing import BREAK_SECONDS, pcm16_to_floats
from .agora_naming import with_article
from .agora_introductions import (IntroductionSession, SAMPLES_NEEDED, cancels,
                                  find_forget_request, find_introduction,
                                  name_from_answer, says_no, says_yes)
from .agora_senses import SceneMemory, read_frame, utterance_signature, word_shapes

# Expression processing
from .offline_ai_expression import (
    process_audio_prosody,
    process_visual_gesture,
    AffectState,
    play_animation,
    VoiceGnome,
    VisualCompetency
)

# Corpus training - optional, only needed for training mode
try:
    from .offline_ai_corpus_trainer import CorpusTrainer, quick_train_ai
    HAS_CORPUS_TRAINER = True
except ImportError as e:
    CorpusTrainer = None
    quick_train_ai = None
    HAS_CORPUS_TRAINER = False
    logging.getLogger(__name__).info(f"[RUNTIME] Corpus trainer not available: {e}")

logger = logging.getLogger(__name__)

# Seconds a thing must be out of view before seeing it again counts as a new sighting
SIGHTING_GAP = 3.0
LIVE_FRAME_SECONDS = 5.0     # a camera frame this recent counts as what it sees now

# ============================================================================
# SAFE SCHEDULING HELPERS
# ============================================================================

def schedule_once(callback, delay=0):
    """Safely schedule a callback using Clock or threading fallback.

    Accepts both ``lambda: ...`` and Kivy-style ``lambda dt: ...``.
    """
    _shared_schedule_once(callback, delay)

def schedule_interval(callback, interval):
    """Safely schedule a recurring callback using Clock or threading fallback."""
    if Clock is not None:
        return Clock.schedule_interval(lambda dt: callback(), interval)
    else:
        # Threading fallback for interval
        import threading
        def repeat():
            while True:
                time.sleep(interval)
                callback()
        t = threading.Thread(target=repeat, daemon=True)
        t.start()
        return t

# ============================================================================
# 1. STATE MACHINE
# ============================================================================

# Seconds of quiet after its last words before an introvert may bring up an interest.
INTROVERT_LULL = 15


class AIRuntimeState(Enum):
    """Canonical Runtime State Machine."""
    BOOT = "boot"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    CONSOLIDATING = "consolidating"
    TRAINING = "training"
    SHUTDOWN = "shutdown"


class InteractionMode(Enum):
    """User-selected interaction mode."""
    INTROVERT = "introvert"
    EXTROVERT = "extrovert"


# ============================================================================
# 2. SIGNAL DATA STRUCTURES
# ============================================================================

@dataclass
class AudioSignal:
    """Audio-derived signals for expression system."""
    pitch: float = 0.5
    tempo: float = 0.5
    volume: float = 0.5
    is_speech: bool = True
    has_emphasis: bool = False
    phonetic_signature: Optional[str] = None
    voice_fingerprint: Optional[str] = None
    timestamp: float = 0.0
    
    def to_prosody_tuple(self) -> tuple:
        return (self.pitch, self.tempo, self.volume)


@dataclass
class VisualSignal:
    """Visual-derived signals for expression system."""
    faces_detected: int = 0
    primary_face_x: float = 0.5
    primary_face_y: float = 0.5
    face_size: float = 0.0
    user_smiling: bool = False
    user_frowning: bool = False
    user_surprised: bool = False
    eye_contact: bool = False
    sudden_motion: bool = False
    objects_detected: List[str] = None
    brightness: float = 0.5
    motion_level: float = 0.0
    timestamp: float = 0.0
    
    def __post_init__(self):
        if self.objects_detected is None:
            self.objects_detected = []
    
    def to_observation_dict(self) -> Dict[str, Any]:
        return {
            "faces_detected": self.faces_detected,
            "user_smiling": self.user_smiling,
            "user_frowning": self.user_frowning,
            "user_surprised": self.user_surprised,
            "eye_contact": self.eye_contact,
            "sudden_motion": self.sudden_motion,
            "smile": self.user_smiling,
        }


@dataclass
class PhoneticSignal:
    """Phonetic evolution signal."""
    signature: str
    text_content: Optional[str] = None
    intent: Optional[str] = None
    spectral_features: Optional[Dict] = None
    timestamp: float = 0.0


@dataclass
class SoundEvent:
    """Sound classification for sound concept memory."""
    sound_class: str  # "speech", "music", "ambient", "alarm", "impulse"
    confidence: float
    acoustic_vector: Optional[List[float]] = None
    timestamp: float = 0.0


# ============================================================================
# 3. UI ADAPTER
# ============================================================================

# Size of the introvert's resting bubble, relative to the full face.
IDLE_BUBBLE_SCALE = 0.6


class AIRuntimeUIAdapter:
    """Interface between Runtime and UI."""

    def __init__(self, screen: Any):
        self.screen = screen
        self._is_bubble = False

    @property
    def ai_instance(self):
        """Get AI instance from screen (may be set after adapter creation)."""
        return getattr(self.screen, 'ai_instance', None)

    def set_idle(self, is_introvert: bool = True) -> None:
        """Set idle state - introvert collapses to bubble, extrovert dims."""
        if hasattr(self.screen, '_hide_speech'):
            self.screen._hide_speech()

        ai = self.ai_instance
        if ai and hasattr(ai, 'face_animator'):
            try:
                if is_introvert:
                    # Introvert: Collapse to a resting bubble. It stays large
                    # enough to read as a face on the chat screen's stage.
                    ai.face_animator.animate("scale", IDLE_BUBBLE_SCALE, 0.6, easing="in_out_quad")
                    ai.face_animator.animate("alpha", 0.7, 0.5)
                    ai.face_animator.animate("mouth_open", 0.0, 0.3)
                    ai.face_animator.animate("eye_open_l", 0.3, 0.5)
                    ai.face_animator.animate("eye_open_r", 0.3, 0.5)
                    self._is_bubble = True
                else:
                    # Extrovert: Just dim slightly, stay full size
                    ai.face_animator.animate("alpha", 0.6, 0.8)
                    ai.face_animator.animate("mouth_open", 0.0, 0.5)
                    ai.face_animator.animate("gaze_y", 0.0, 0.5)
                    self._is_bubble = False
            except Exception as e:
                logger.debug(f"[UI] Idle animation error: {e}")
        logger.debug(f"[UI] IDLE (bubble={self._is_bubble})")

    def _wake_face(self, ai) -> None:
        """Expand from the resting bubble to the full, bright face."""
        if self._is_bubble or getattr(getattr(ai, 'face_state', None), 'scale', 1.0) < 0.95:
            ai.face_animator.animate("scale", 1.0, 0.4, easing="out_back")
            self._is_bubble = False
        ai.face_animator.animate("alpha", 1.0, 0.3)

    def set_listening(self) -> None:
        """Expand from bubble if needed and show listening state."""
        if hasattr(self.screen, '_show_speech'):
            self.screen._show_speech("Listening...", is_ai=False)

        ai = self.ai_instance
        if ai and hasattr(ai, 'face_animator'):
            try:
                # Always expand from bubble first
                self._wake_face(ai)
                ai.face_animator.animate("eye_open_l", 0.8, 0.3)
                ai.face_animator.animate("eye_open_r", 0.8, 0.3)
                ai.face_animator.animate("gaze_x", 0.0, 0.3)
                ai.face_animator.animate("gaze_y", 0.0, 0.3)
                logger.info("[UI] Face expanded to listening state")
            except Exception as e:
                logger.error(f"[UI] Listening animation error: {e}")
        else:
            logger.warning(f"[UI] No face_animator available for listening state")
    
    def set_thinking(self) -> None:
        if hasattr(self.screen, '_show_speech'):
            self.screen._show_speech("Thinking...", is_ai=True)
        ai = self.ai_instance
        if ai and hasattr(ai, 'face_animator'):
            try:
                self._wake_face(ai)
                ai.face_animator.animate("eye_open_l", 0.9, 0.3)
                ai.face_animator.animate("eye_open_r", 0.9, 0.3)
                ai.face_animator.animate("gaze_y", 0.0, 0.3)
                ai.face_animator.animate("gaze_x", 0.08, 0.4)
                ai.face_animator.animate("brow_raise", 0.1, 0.5)
                ai.face_animator.animate("mouth_curve", 0.05, 0.3)
            except:
                pass
        logger.debug("[UI] THINKING")

    def set_speaking(self, text: str) -> None:
        if hasattr(self.screen, '_show_speech'):
            self.screen._show_speech(text, is_ai=True)
        ai = self.ai_instance
        if ai and hasattr(ai, 'face_animator'):
            try:
                self._wake_face(ai)
                ai.face_animator.animate("eye_open_l", 1.0, 0.3)
                ai.face_animator.animate("eye_open_r", 1.0, 0.3)
                ai.face_animator.animate("gaze_y", 0.05, 0.3)
                ai.face_animator.animate("gaze_x", 0.0, 0.3)
                ai.face_animator.animate("brow_raise", 0.0, 0.3)
                ai.face_animator.animate("mouth_curve", 0.1, 0.2)
            except:
                pass
        logger.debug(f"[UI] SPEAKING: {text[:50]}...")
    
    def set_consolidating(self) -> None:
        if hasattr(self.screen, '_show_speech'):
            self.screen._show_speech("Consolidating...", is_ai=True)
        logger.debug("[UI] CONSOLIDATING")
    
    def show_wake_acknowledgment(self) -> None:
        ai = self.ai_instance
        if ai and hasattr(ai, 'face_animator'):
            try:
                # Force alpha to full first (in case it was dimmed in idle)
                ai.face_animator.animate("alpha", 1.0, 0.1)
                ai.face_animator.animate("eye_open_l", 1.0, 0.1)
                ai.face_animator.animate("eye_open_r", 1.0, 0.1)
                ai.face_animator.animate("brow_raise", 0.2, 0.2)
                if hasattr(ai, 'emote_system'):
                    ai.emote_system.trigger_gesture("blink")
                logger.info("[UI] Wake acknowledgment shown")
            except Exception as e:
                logger.error(f"[UI] Wake ack error: {e}")


# ============================================================================
# 4. RUNTIME AUTHORITY
# ============================================================================

class OfflineAIRuntime:
    """
    SINGLE AUTHORITY over AI lifecycle, I/O, and state.
    
    FULL EXPRESSION SIGNAL ROUTING:
    - Audio prosody → AI.affect
    - Visual observations → AI.affect
    - Phonetic signatures → AI.audio.phonetic_lexemes (evolution)
    - Voice fingerprints → AI.voice_profiles (speaker recognition)
    - Sound classes → AI.audio.sound_concept_memory
    - Visual percepts → AI.vision.percept_templates (evolution)
    - TTS phonemes → AI.lip_sync
    - User interrupt → AI.emote_system
    """
    
    def __init__(
        self,
        ai: Any,
        ui_adapter: AIRuntimeUIAdapter,
        interaction_mode: InteractionMode = InteractionMode.INTROVERT,
        language: str = "en-US",
        enable_vision: bool = True,
        enable_corpus_training: bool = False,
        audio_engine=None
    ):
        self.ai = ai
        self.ui = ui_adapter
        if ai is not None:
            # its organs as they are now, for its sense of itself (agora_selfmodel)
            try:
                ai.sense_state = self.sense_state
            except Exception:
                pass
        self.mode = interaction_mode
        
        # State machine
        self.state = AIRuntimeState.BOOT
        self.previous_state: Optional[AIRuntimeState] = None
        self.last_state_change = time.time()
        
        # Audio subsystem
        self.audio = audio_engine if audio_engine is not None else create_audio_engine(language)
        self.audio.on_speech_result = self._on_speech_result
        self.audio.on_speaking_complete = self._on_speech_complete
        if hasattr(self.audio, "on_quiet"):
            self.audio.on_quiet = self._on_quiet
        
        # Vision subsystem
        self.vision = None
        if enable_vision:
            self.vision = create_vision_capture("front")
            self.vision.on_person_present = self._on_person_present
            self.vision.on_frame = self._on_vision_frame
        
        # Corpus trainer
        self.corpus_trainer = None
        if enable_corpus_training and HAS_CORPUS_TRAINER and CorpusTrainer:
            self.corpus_trainer = CorpusTrainer(ai)
        
        # Control phrases
        self.wake_phrases = ["come on", "ko", "hey", "okay"]
        self.dismiss_phrases = [
            "goodbye", "bye", "see you", "go away", "dismiss",
            "sleep", "rest", "that's all", "im done", "i'm done", "later"
        ]
        
        # AI name
        self.ai_name = ""
        # Local pronunciation store (NameLearningStore), set by the app.
        self.name_store = None
        self._session_pronunciations = {}
        self._pending_voice = None
        self._introduction = None
        self._held_pcm = None
        # The companion's own voice, fixed at birth (set by the app).
        self.birth_voice = None
        # The admin voice lab (engine/agora_voice_lab.py): a layer over the birth
        # voice with gender, genes and the mix chain. None for everyone else.
        self.voice_lab = None
        
        # State tracking
        self.listening_enabled = False
        self.speech_in_progress = False
        
        # Expression signals
        self._last_audio_signal = AudioSignal()
        self._last_visual_signal = VisualSignal()

        # What the camera has really shown lately, and the last frame's
        # brightness grid (for movement).
        self.scene = SceneMemory()
        self._last_luma = None
        self._last_sighting = {}
        self._input_params = None
        
        # Tracking
        self._consolidation_pending = False
        self._last_interaction_time = time.time()
        self._idle_consolidation_timeout = 45
        self._intro_complete = False
        self._first_boot = False
        self._pre_armed = False

        # Idle timeout configuration (extrovert waits longer before going idle)
        self._introvert_idle_timeout = 30   # seconds of silence before idle
        self._extrovert_idle_timeout = 120  # extrovert waits longer
        self._extrovert_spontaneous_interval = (45, 90)  # random interval for spontaneous speech

        # Spontaneous speech tracking
        self._last_spontaneous_time = time.time()
        self._last_owner_time = 0.0          # when the owner last spoke or typed
        self._spontaneous_phrases = [
            "Just thinking about things...",
            "It's nice spending time with you.",
            "Anything on your mind?",
            "I'm here if you want to chat.",
            "Hey, what are you up to?",
        ]

        # Evolution queue - changes queued during interaction, processed at consolidation
        self._evolution_queue = {
            "lexicon": [],      # Lexical updates to process
            "audio": [],        # Phonetic/sound updates
            "vision": [],       # Visual percept updates
            "language": [],     # Intent/template updates
            "habit": [],        # Habit pattern updates
        }

        # Events
        self._scheduled_events = []
        self._expression_update_event = None
        self._idle_check_event = None

        logger.info(f"[RUNTIME] Initialized (mode={interaction_mode.value})")
    
    # ========================================================================
    # LIFECYCLE
    # ========================================================================
    
    def boot(self) -> bool:
        """Boot the runtime."""
        if self.state != AIRuntimeState.BOOT:
            return False

        self._transition_to(AIRuntimeState.IDLE)
        is_introvert = (self.mode == InteractionMode.INTROVERT)
        self.ui.set_idle(is_introvert=is_introvert)
        
        # Try to enable listening - audio engine uses lazy init
        # so it might not be ready immediately
        listening_started = self.enable_listening()
        if not listening_started:
            # Retry after delay to give audio time to initialize
            def _retry_listening(dt):
                if self.state == AIRuntimeState.IDLE:
                    result = self.enable_listening()
                    logger.info(f"[RUNTIME] Retry listening: {result}")
            schedule_once(_retry_listening, 1.0)

        if self.vision:
            vision_started = self.vision.start()
            if not vision_started:
                # Retry after delay (permissions might not be granted yet)
                def _retry_vision():
                    if self.vision and not self.vision.is_active():
                        result = self.vision.start()
                        logger.info(f"[RUNTIME] Retry vision: {result}")
                schedule_once(_retry_vision, 1.5)

        self._start_expression_loop()
        self._start_idle_check_loop()

        logger.info("[RUNTIME] Boot complete")
        return True

    def prepare_for_summon(self):
        """Pre-initialize I/O engines without asserting authority."""
        logger.info("[RUNTIME] Pre-arming I/O engines for summon...")

        # Start both Android audio engines now; each takes a moment to come up.
        if hasattr(self.audio, 'warm_up'):
            try:
                self.audio.warm_up()
            except Exception as e:
                logger.warning(f"[RUNTIME] Audio warm-up error: {e}")

        # Force lazy initialization of TTS
        if hasattr(self.audio, 'tts'):
            _ = self.audio.tts.is_ready

        # Force lazy initialization of speech recognizer
        if hasattr(self.audio, 'recognizer'):
            _ = self.audio.recognizer.is_ready

        # Force lazy initialization of vision capture (if enabled)
        if self.vision and hasattr(self.vision, 'camera'):
            _ = getattr(self.vision.camera, 'state', None)

        # Bind callbacks if not already bound
        self.audio.on_speech_result = self._on_speech_result
        self.audio.on_speaking_complete = self._on_speech_complete

        # Record internal readiness flags
        self._pre_armed = True
        logger.info("[RUNTIME] Pre-arm complete")

    def _request_audio_focus(self) -> bool:
        """Explicitly request audio focus on Android."""
        if not IS_ANDROID or not JNIUS_AVAILABLE:
            return True

        try:
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            Context = autoclass('android.content.Context')
            AudioManager = autoclass('android.media.AudioManager')

            activity = PythonActivity.mActivity
            audio_manager = activity.getSystemService(Context.AUDIO_SERVICE)

            # Request focus - AUDIOFOCUS_GAIN = 1, STREAM_MUSIC = 3
            result = audio_manager.requestAudioFocus(None, 3, 1)
            granted = (result == 1) # AUDIOFOCUS_REQUEST_GRANTED = 1
            logger.info(f"[RUNTIME] Audio focus request: {'GRANTED' if granted else 'DENIED'}")
            return granted
        except Exception as e:
            logger.error(f"[RUNTIME] Audio focus request failed: {e}")
            return False

    def reinit_after_permissions(self):
        """
        Called after Android permissions are granted.
        Re-initializes audio and vision if they failed initially.
        """
        logger.info("[RUNTIME] Reinitializing after permissions grant...")

        # Retry audio
        if not self.audio.is_ready:
            logger.info("[RUNTIME] Retrying audio initialization...")
            # Force lazy init
            _ = self.audio.is_ready
            schedule_once(lambda: self.enable_listening(), 0.5)

        # Retry vision
        if self.vision and not self.vision.is_active():
            logger.info("[RUNTIME] Retrying vision initialization...")
            self.vision.start()
    
    def shutdown(self) -> None:
        """Shutdown the runtime."""
        logger.info("[RUNTIME] Shutting down...")

        # Process any queued evolution before shutdown
        self._process_evolution_queue()

        self._stop_expression_loop()
        self._stop_idle_check_loop()

        for event in self._scheduled_events:
            try:
                event.cancel()
            except:
                pass
        self._scheduled_events.clear()

        self.disable_listening()
        self.audio.stop_speaking()
        self.audio.shutdown()

        if self.vision:
            self.vision.stop()

        self._transition_to(AIRuntimeState.SHUTDOWN)
    
    def summon(self, trigger: str, is_first_boot: bool = False) -> bool:
        """Summon the AI."""
        if self.state not in [AIRuntimeState.IDLE, AIRuntimeState.BOOT]:
            logger.warning(f"[RUNTIME] Cannot summon - invalid state: {self.state}")
            return False
        
        logger.info(f"[RUNTIME] Summoned: {trigger}")
        
        self.ai_name = self._extract_ai_name(trigger)
        if self.ai:
            self.ai.ai_name = self.ai_name
            logger.info(f"[RUNTIME] AI name set to: {self.ai_name}")
        else:
            logger.error("[RUNTIME] No AI instance available!")
        
        self._first_boot = is_first_boot
        
        # --- MANDATORY CANONICAL ACTIVATION SEQUENCE (ANDROID-CORRECT) ---

        # 1. Transition runtime state to LISTENING / ENGAGED
        logger.info("[RUNTIME] Transitioning to LISTENING...")
        self._transition_to(AIRuntimeState.LISTENING)

        # 2. Request audio focus
        self._request_audio_focus()

        # 3. Issue TTS intro speak() request (fire-and-forget)
        logger.info("[RUNTIME] Issuing TTS intro speak request...")
        self._speak_text("Initializing.", on_complete=None)

        # 4. Immediately proceed with intro logic, UI activation, face attachment, and vision activation
        # DO NOT wait for onStart or is_speaking. Progression is gated only on platform-guaranteed signals.

        if self.vision and not self.vision.is_active():
            logger.info("[RUNTIME] Activating vision...")
            self.vision.start()

        self._continue_summon(trigger, is_first_boot)

        return True

    def _continue_summon(self, trigger: str, is_first_boot: bool):
        """Persona logic and intro sequence."""
        logger.info("[RUNTIME] Enabling listening...")
        listening_result = self.enable_listening()
        logger.info(f"[RUNTIME] Listening enabled: {listening_result}")
        
        logger.info("[RUNTIME] Showing wake acknowledgment...")
        self.ui.show_wake_acknowledgment()
        
        # Voice profile recognition on summon
        if trigger and self.ai and hasattr(self.ai, 'voice_profiles'):
            voice_fp = self._extract_voice_fingerprint(trigger)
            if voice_fp:
                profile = self.ai.voice_profiles.identify_voice(voice_fp)
                logger.info(f"[RUNTIME] Voice profile: {profile.fingerprint[:16]}...")
        
        if self.ai and hasattr(self.ai, 'summon'):
            from .offline_ai_expression import OnboardingProfile
            profile = OnboardingProfile(
                user_name=getattr(self.ai, 'user_name', 'User'),
                ai_name=self.ai_name,
                favorite_color=getattr(self.ai, 'favorite_color', 'blue'),
                mode="extrovert" if self.mode == InteractionMode.EXTROVERT else "introvert",
                wake_phrase=trigger
            )
            profile.birth_record = getattr(getattr(self.ai, "onboarding_profile", None),
                                           "birth_record", None)
            self.ai.summon(trigger, profile=profile)
        
        # Intro/return greeting belongs to AI.summon, not two separate speakers.
    
    def dismiss(self) -> bool:
        """Dismiss the AI."""
        if self.state == AIRuntimeState.IDLE:
            return False
        
        logger.info("[RUNTIME] Dismissal")
        self.audio.stop_speaking()
        self._transition_to(AIRuntimeState.CONSOLIDATING)
        
        farewell = self._get_farewell()
        # Said in the chat as well as aloud: a typed "good night" got no reply on screen
        # (Dec 19 whole-app drive), because only on_response_ready showed the words.
        try:
            self.ui.set_speaking(farewell)
        except Exception as e:
            logger.debug(f"[RUNTIME] Farewell not shown: {e}")
        self._speak_text(farewell, on_complete=self._post_dismiss_consolidation)
        
        return True
    
    def _post_dismiss_consolidation(self):
        """Post-dismissal consolidation - processes queued evolution updates."""
        # First process any queued evolution updates
        self._process_evolution_queue()

        # Then run AI's consolidation stage
        if self.ai and hasattr(self.ai, 'consolidation_stage'):
            try:
                self.ai.consolidation_stage()
            except Exception as e:
                logger.error(f"[RUNTIME] Consolidation error: {e}")

        is_introvert = (self.mode == InteractionMode.INTROVERT)
        self._transition_to(AIRuntimeState.IDLE)
        self.ui.set_idle(is_introvert=is_introvert)
        self.enable_listening()

    # ========================================================================
    # EVOLUTION QUEUE - Changes queued during interaction, applied at consolidation
    # ========================================================================

    def queue_evolution(self, category: str, update: dict):
        """
        Queue an evolution update to be processed during consolidation.
        This prevents behavior changes mid-interaction.

        Categories: lexicon, audio, vision, language, habit
        """
        if category in self._evolution_queue:
            self._evolution_queue[category].append(update)
            logger.debug(f"[RUNTIME] Queued {category} evolution: {len(self._evolution_queue[category])} pending")

    def pause(self) -> None:
        """Let go of the camera and microphone while the app is in the background.

        Android takes the camera and microphone away from an app it can no
        longer see, and a camera left running then calls into a paused app.
        Its own guidance is to release both in onPause and take them back in
        onResume; this does that, and remembers what was on.
        """
        self.flush_learning()
        self._resume_listening = bool(self.listening_enabled)
        self._resume_vision = bool(self.vision)
        try:
            self.disable_listening(discard=True, keep_mic=False)
        except Exception as e:
            logger.warning(f"[RUNTIME] Could not stop listening on pause: {e}")
        try:
            self.audio.stop_speaking()
        except Exception as e:
            logger.warning(f"[RUNTIME] Could not stop speaking on pause: {e}")
        if self.vision:
            try:
                self.vision.stop()
            except Exception as e:
                logger.warning(f"[RUNTIME] Could not stop the camera on pause: {e}")
        self.paused = True
        logger.info("[RUNTIME] Paused: camera and microphone released")

    def resume(self) -> None:
        """Take the camera and microphone back once the app is in view again."""
        if not getattr(self, "paused", False):
            return
        self.paused = False
        if getattr(self, "_resume_vision", False) and self.vision:
            try:
                self.vision.start()
            except Exception as e:
                logger.warning(f"[RUNTIME] Could not restart the camera on resume: {e}")
        if getattr(self, "_resume_listening", False):
            def _listen(*_):
                if not getattr(self, "paused", False):
                    try:
                        self.enable_listening()
                    except Exception as e:
                        logger.warning(f"[RUNTIME] Could not listen again on resume: {e}")
            schedule_once(_listen, 0.5)
        logger.info("[RUNTIME] Resumed")

    def flush_learning(self):
        """Apply queued learning now (the app calls this when it is paused)."""
        try:
            self._process_evolution_queue()
        except Exception as e:
            logger.warning(f"[RUNTIME] Could not apply queued learning: {e}")

    def _process_evolution_queue(self):
        """Process all queued evolution updates during consolidation."""
        if not self.ai:
            return

        total_processed = 0

        # Process lexicon updates
        for update in self._evolution_queue.get("lexicon", []):
            try:
                if hasattr(self.ai, 'lexicon') and self.ai.lexicon:
                    if update.get("action") == "record":
                        self.ai.lexicon.process_text(update.get("text", ""), update.get("intent"))
                    total_processed += 1
            except Exception as e:
                logger.debug(f"[RUNTIME] Lexicon evolution error: {e}")

        # Process audio/phonetic updates
        for update in self._evolution_queue.get("audio", []):
            try:
                if update.get("action") == "sound":
                    self._consolidate_sound(update)
                    total_processed += 1
                    continue
                if update.get("action") == "voice":
                    self._consolidate_voice(update)
                    total_processed += 1
                    continue
                if hasattr(self.ai, 'audio') and self.ai.audio:
                    self.ai.audio.record_audio_interaction(
                        audio_features=update.get("features", {}),
                        text_content=update.get("text"),
                        intent=update.get("intent")
                    )
                    # Each heard word keeps the sound shapes it was heard with.
                    bindings = getattr(getattr(self.ai.audio, "phonetic_memory", None),
                                       "word_bindings", None)
                    for word, shape in (update.get("word_shapes") or {}).items():
                        if bindings is not None and shape not in bindings[word]:
                            bindings[word].append(shape)
                        self._consolidate_word_sound(word, shape, update.get("intent"))
                    total_processed += 1
            except Exception as e:
                logger.debug(f"[RUNTIME] Audio evolution error: {e}")

        # Process vision updates
        for update in self._evolution_queue.get("vision", []):
            try:
                if hasattr(self.ai, 'vision') and self.ai.vision:
                    if update.get("action") == "sighting":
                        self._consolidate_sighting(update)
                    elif update.get("action") == "grounding":
                        self.ai.vision.record_grounding(
                            update.get("intent", ""),
                            update.get("lexeme", ""),
                            update.get("visual_concept", ""),
                            update.get("sound_class", "speech")
                        )
                    total_processed += 1
            except Exception as e:
                logger.debug(f"[RUNTIME] Vision evolution error: {e}")

        # Process language/intent updates
        for update in self._evolution_queue.get("language", []):
            try:
                if hasattr(self.ai, 'language') and self.ai.language:
                    if hasattr(self.ai.language, 'intent_evolution') and self.ai.language.intent_evolution:
                        evo = self.ai.language.intent_evolution.evo
                        if evo and update.get("co_occurrence"):
                            evo.record_co_occurrence(
                                update["co_occurrence"][0],
                                update["co_occurrence"][1]
                            )
                    total_processed += 1
            except Exception as e:
                logger.debug(f"[RUNTIME] Language evolution error: {e}")

        # Process habit updates
        for update in self._evolution_queue.get("habit", []):
            try:
                if hasattr(self.ai, 'habit_engine') and self.ai.habit_engine:
                    if update.get("pattern"):
                        self.ai.habit_engine.record_pattern(update["pattern"])
                    total_processed += 1
            except Exception as e:
                logger.debug(f"[RUNTIME] Habit evolution error: {e}")

        ledger = getattr(self.ai, "competency", None)
        if ledger is not None and total_processed:
            try:
                if getattr(self.ai, "lexicon", None) is not None:
                    ledger.sync_literacy(self.ai.lexicon)
                ledger.save()
                logger.info(f"[RUNTIME] Competency levels {ledger.levels()}")
            except Exception as e:
                logger.debug(f"[RUNTIME] Competency save error: {e}")

        # Clear queues after processing
        for key in self._evolution_queue:
            self._evolution_queue[key] = []

        if total_processed > 0:
            logger.info(f"[RUNTIME] Processed {total_processed} queued evolution updates")
    
    # ========================================================================
    # EXPRESSION SIGNAL ROUTING (COMPLETE)
    # ========================================================================
    
    def _start_expression_loop(self):
        """Start expression update loop."""
        def _update():
            self._update_expression_systems()

        self._expression_update_event = schedule_interval(_update, 1.0 / 30)

    def _stop_expression_loop(self):
        """Stop expression loop."""
        if self._expression_update_event:
            try:
                self._expression_update_event.cancel()
            except:
                pass
            self._expression_update_event = None

    def _start_idle_check_loop(self):
        """Start loop that checks for idle timeout and spontaneous speech."""
        def _check():
            self._check_idle_timeout()

        self._idle_check_event = schedule_interval(_check, 5.0)  # Check every 5 seconds

    def _stop_idle_check_loop(self):
        """Stop idle check loop."""
        if self._idle_check_event:
            try:
                self._idle_check_event.cancel()
            except:
                pass
            self._idle_check_event = None

    def _check_idle_timeout(self):
        """Check if we should transition to idle or trigger spontaneous speech."""
        if self.state in [AIRuntimeState.SPEAKING, AIRuntimeState.THINKING,
                          AIRuntimeState.CONSOLIDATING, AIRuntimeState.TRAINING]:
            return

        now = time.time()
        time_since_interaction = now - self._last_interaction_time

        # Determine timeout based on mode
        if self.mode == InteractionMode.INTROVERT:
            idle_timeout = self._introvert_idle_timeout
        else:
            idle_timeout = self._extrovert_idle_timeout

        # If in LISTENING and past timeout, go to IDLE
        if self.state == AIRuntimeState.LISTENING and time_since_interaction > idle_timeout:
            logger.info(f"[RUNTIME] Idle timeout ({time_since_interaction:.1f}s > {idle_timeout}s)")
            self._transition_to(AIRuntimeState.IDLE)
            is_introvert = (self.mode == InteractionMode.INTROVERT)
            self.ui.set_idle(is_introvert=is_introvert)
            return

        # An introvert speaks up only in a lull, once, and only about an interest that
        # has held (maintained or more): before its own silence rests it
        if self.mode == InteractionMode.INTROVERT and self.state == AIRuntimeState.LISTENING \
                and INTROVERT_LULL <= time_since_interaction < idle_timeout \
                and self._last_spontaneous_time < getattr(self, "_last_owner_time", 0.0):
            self._trigger_spontaneous_speech(min_phase="maintained", stock=False)
            self._last_spontaneous_time = now
            return

        # Extrovert spontaneous speech (only when listening, not idle)
        if self.mode == InteractionMode.EXTROVERT and self.state == AIRuntimeState.LISTENING:
            time_since_spontaneous = now - self._last_spontaneous_time
            min_interval, max_interval = self._extrovert_spontaneous_interval

            import random
            threshold = random.uniform(min_interval, max_interval)

            if time_since_spontaneous > threshold:
                self._trigger_spontaneous_speech()
                self._last_spontaneous_time = now

    def _trigger_spontaneous_speech(self, min_phase: str = "triggered", stock: bool = True):
        """Say something unprompted. What its own interests bring up comes first (Sir, Dec
        19: "Yes, let them steer"); a stock line only for an extrovert with none yet. It
        goes through the same path as a reply, so it shows in the chat as well as aloud."""
        if self.state != AIRuntimeState.LISTENING:
            return

        import random
        phrase = None
        if self.ai and hasattr(self.ai, 'get_spontaneous_thought'):
            try:
                phrase = self.ai.get_spontaneous_thought(min_phase=min_phase)
            except Exception as e:
                logger.debug(f"[RUNTIME] No thought of its own: {e}")
        if not phrase:
            if not stock:
                return
            phrase = random.choice(self._spontaneous_phrases)

        logger.info(f"[RUNTIME] Spontaneous speech: {phrase}")
        self._last_interaction_time = time.time()
        self.on_response_ready(phrase)

    def _update_expression_systems(self):
        """Update all expression subsystems (30 FPS loop)."""
        if not self.ai:
            return

        dt = 1.0 / 30

        # Face animator (processes animation tracks)
        if hasattr(self.ai, 'face_animator') and self.ai.face_animator:
            try:
                self.ai.face_animator.update(dt)
            except Exception as e:
                logger.debug(f"[RUNTIME] Face animator error: {e}")

        # Emote runtime (affect decay, idle gestures, micro-reactions)
        if hasattr(self.ai, 'emote_runtime') and self.ai.emote_runtime:
            try:
                self.ai.emote_runtime.update()
            except Exception as e:
                logger.debug(f"[RUNTIME] Emote error: {e}")

        # Creative face engine
        if hasattr(self.ai, 'creative_face') and self.ai.creative_face:
            try:
                self.ai.creative_face.update(dt)
            except:
                pass

        # Lip sync engine (processes phoneme queue)
        if hasattr(self.ai, 'lip_sync') and self.ai.lip_sync:
            try:
                if hasattr(self.ai.lip_sync, 'update'):
                    self.ai.lip_sync.update(dt)
            except:
                pass

        # Micro-reaction engine (handles visual observation reactions)
        if hasattr(self.ai, 'micro_react') and self.ai.micro_react:
            try:
                if hasattr(self.ai.micro_react, 'update'):
                    self.ai.micro_react.update(dt)
            except:
                pass

        # Persona drift (subtle personality shifts - low frequency)
        # Only update occasionally, not every frame
        if hasattr(self, '_persona_drift_counter'):
            self._persona_drift_counter += 1
        else:
            self._persona_drift_counter = 0

        if self._persona_drift_counter >= 900:  # Every 30 seconds at 30fps
            self._persona_drift_counter = 0
            if hasattr(self.ai, 'persona_drift') and self.ai.persona_drift:
                try:
                    self.ai.persona_drift.drift_step()
                except:
                    pass
    
    # ---- AUDIO SIGNALS ----
    
    def process_audio_prosody(self, signal: AudioSignal):
        """Route audio prosody to affect and voice systems."""
        if not self.ai:
            return
        
        # Update affect
        if hasattr(self.ai, 'affect'):
            try:
                process_audio_prosody(
                    signal.pitch, signal.tempo, signal.volume,
                    self.ai.affect
                )
            except:
                pass
        
        # Update voice bridge for TTS modulation
        if hasattr(self.ai, 'voice_bridge') and self.ai.voice_bridge:
            try:
                self.ai.voice_bridge.apply_affect(self.ai.affect)
            except:
                pass
        
        # Update Voice Gnome (voice genome) if available
        if hasattr(self.ai, 'governor') and self.ai.governor:
            try:
                params = self.ai.governor.get_personalized_parameters()
                voice_gnome_data = params.get("voice_gnome", {})
                # Modulate based on prosody
                voice_gnome_data["pitch"] = signal.pitch
                voice_gnome_data["rate"] = 0.5 + (signal.tempo - 0.5) * 0.5
            except:
                pass
        
        self._last_audio_signal = signal
    
    def process_phonetic_signature(self, signal: PhoneticSignal):
        """
        Route phonetic signatures to phonetic lexeme evolution.
        Evolution is QUEUED for consolidation, not applied immediately.
        """
        if not self.ai:
            return

        # Queue for consolidation instead of immediate update
        self.queue_evolution("audio", {
            "features": {
                "phonetic_signature": signal.signature,
                "spectral_features": signal.spectral_features or {},
            },
            "text": signal.text_content,
            "intent": signal.intent
        })

        logger.debug(f"[RUNTIME] Phonetic signature queued: {signal.signature}")

    def process_sound_event(self, event: SoundEvent):
        """
        Route sound events to sound concept memory.
        Evolution is QUEUED for consolidation, not applied immediately.
        """
        if not self.ai:
            return

        # Queue for consolidation instead of immediate update
        self.queue_evolution("audio", {
            "features": {
                "acoustic_vector": event.acoustic_vector or [0.5] * 64,
                "category": event.sound_class,
            },
            "intent": event.sound_class.upper()
        })

        # Visual reactions ARE immediate (they don't change learned behavior)
        if event.sound_class == "alarm" and hasattr(self.ai, 'emote_system'):
            try:
                self.ai.emote_system.trigger_gesture("surprise")
            except:
                pass

        logger.debug(f"[RUNTIME] Sound event queued: {event.sound_class}")
    
    def process_voice_recognition(self, fingerprint: str, text: str = None):
        """
        Process voice fingerprint for speaker recognition.
        Routes to voice_profiles for identification.
        """
        if not self.ai or not hasattr(self.ai, 'voice_profiles'):
            return None
        
        try:
            profile = self.ai.voice_profiles.identify_voice(fingerprint)
            
            # Store in memory if text available
            if text and hasattr(self.ai, 'memory'):
                # Associate this voice with the interaction
                pass
            
            logger.debug(f"[RUNTIME] Voice recognized: {fingerprint[:16]}...")
            return profile
        except Exception as e:
            logger.debug(f"[RUNTIME] Voice recognition error: {e}")
            return None
    
    # ---- VISUAL SIGNALS ----
    
    def process_visual_gesture(self, signal: VisualSignal):
        """Route visual observations to affect and vision systems."""
        if not self.ai:
            return
        
        obs = signal.to_observation_dict()
        
        # Update affect
        if hasattr(self.ai, 'affect'):
            try:
                process_visual_gesture(obs, self.ai.affect)
            except:
                pass
        
        # Update micro-reaction engine
        if hasattr(self.ai, 'micro_react') and self.ai.micro_react:
            try:
                self.ai.micro_react.process_observation(obs)
            except:
                pass
        
        # Visual competency evolution
        if hasattr(self.ai, 'vision') and self.ai.vision:
            try:
                # Create visual analysis for vision manager
                analysis = {
                    "objects": signal.objects_detected or [],
                    "focus_level": 0.5 + signal.face_size * 0.5,
                    "detail_captured": signal.faces_detected > 0
                }
                self.ai.vision.last_analysis = analysis
                # Learning from what is seen happens per sighting at
                # consolidation (_learn_from_sight), not per frame here.
            except:
                pass
        
        # Mirror smile
        if signal.user_smiling and hasattr(self.ai, 'emote_system'):
            try:
                self.ai.emote_system.trigger_gesture("smile")
            except:
                pass
        
        self._last_visual_signal = signal
    
    def process_visual_grounding(self, intent: str, lexeme: str, visual_concept: str, sound_class: str = "speech"):
        """
        Route multimodal grounding to vision system.
        Evolution is QUEUED for consolidation, not applied immediately.
        """
        if not self.ai:
            return

        # Queue for consolidation instead of immediate update
        self.queue_evolution("vision", {
            "action": "grounding",
            "intent": intent,
            "lexeme": lexeme,
            "visual_concept": visual_concept,
            "sound_class": sound_class
        })

        logger.debug(f"[RUNTIME] Grounding queued: {intent}-{lexeme}-{visual_concept}")
    
    # ---- TTS/LIP SYNC ----
    
    def _screen_call(self, name: str, *args):
        """Call an optional hook on the chat screen, if it has one."""
        ui = getattr(self, "ui", None)
        screen = getattr(ui, "screen", None) if ui is not None else None
        hook = getattr(screen, name, None) if screen is not None else None
        if not callable(hook):
            return
        try:
            hook(*args)
        except Exception as e:
            logger.debug(f"[RUNTIME] Screen hook {name} error: {e}")

    def process_tts_phoneme(self, phoneme: str):
        """Route TTS phonemes to lip sync and to the chat screen's face."""
        self._screen_call("on_tts_phoneme", phoneme)
        if not self.ai or not hasattr(self.ai, 'lip_sync'):
            return
        
        try:
            self.ai.lip_sync.on_phoneme(phoneme)
        except Exception:
            pass
    
    def process_tts_word(self, word: str):
        """Process TTS word for additional synchronization."""
        # Could trigger emphasis animations for key words
        pass
    
    # ---- INTERRUPT/REACTION ----
    
    def _handle_interruption(self):
        """Handle user interrupt."""
        logger.info("[RUNTIME] Interruption")
        self.audio.stop_speaking()
        
        if self.ai and hasattr(self.ai, 'emote_system'):
            try:
                self.ai.emote_system.trigger_interrupt_reaction()
            except:
                pass
    
    # ========================================================================
    # AUDIO CALLBACKS
    # ========================================================================
    
    def _on_speech_result(self, text: str) -> None:
        """Handle speech recognition with full signal extraction."""
        if not text or not text.strip():
            return
        
        logger.info(f"[RUNTIME] Audio: {text}")
        self._last_interaction_time = time.time()
        hearing = self._hearing()
        if hearing is not None:
            hearing.note_speech()

        # Show what was heard in the chat, as typed messages are shown.
        screen = getattr(self.ui, "screen", None) if self.ui else None
        if screen is not None and hasattr(screen, "show_heard_text"):
            try:
                screen.show_heard_text(text)
            except Exception as e:
                logger.debug(f"[RUNTIME] Could not show heard text: {e}")
        
        if self.state == AIRuntimeState.SPEAKING:
            self._handle_interruption()
        
        # The recognizer supplies a transcript and loudness. On Android 13+
        # Agora also keeps the sound of the line (its own recording, handed to
        # the recognizer), read in _hear_voice. Never fabricate pitch,
        # phonemes, or a speaker fingerprint from a text hash or the time;
        # only what is measured is passed on.
        self._process_text_input(text, heard=True)

    def _extract_phonetic_signature(self, text: str):
        """Transcript-only callback has no acoustic phonetic signature.

        Heard lines are learned by their word shapes instead (see
        _learn_heard_line), which are labelled as coming from words.
        """
        return None

    def _extract_voice_fingerprint(self, text: str):
        """A spoken name or ASR transcript cannot establish speaker identity."""
        return None
    
    def _on_speech_complete(self) -> None:
        """Handle TTS completion."""
        self.speech_in_progress = False
        self.on_speech_complete()
    
    # ========================================================================
    # VISION CALLBACKS
    # ========================================================================
    
    def _on_person_present(self, present: bool):
        """Handle person presence."""
        visual_signal = VisualSignal(
            faces_detected=1 if present else 0,
            eye_contact=present,
            timestamp=time.time()
        )
        self.process_visual_gesture(visual_signal)
        
        if self.ai and hasattr(self.ai, 'visible'):
            self.ai.visible = present
        self._screen_call("on_person_present", present)

    def _visual_genome(self) -> dict:
        """The vision competency genome (focus, motion, detail...)."""
        vision = getattr(self.ai, "vision", None) if self.ai else None
        genome = getattr(vision, "genome", None) if vision is not None else None
        return genome if isinstance(genome, dict) else {}

    def _visual_gain(self) -> float:
        """How quickly this companion's sight improves (its specialization)."""
        composer = getattr(self.ai, "response_composer", None) if self.ai else None
        try:
            return float(composer.profile.gain_vector().get("visual", 1.0))
        except Exception:
            return 1.0

    def _on_vision_frame(self, frame: VisionFrame):
        """Read a real camera frame and feed what it showed into learning."""
        genome = self._visual_genome()
        reading = None
        luma = getattr(frame, "luma", None)
        if luma and getattr(frame, "grid_width", 0):
            try:
                reading = read_frame(
                    luma, frame.grid_width, frame.grid_height,
                    frame.chroma_u, frame.chroma_v, frame.chroma_width, frame.chroma_height,
                    previous=self._last_luma,
                    motion_sensitivity=genome.get("motion_sensitivity", 0.5),
                    face_count=getattr(frame, "face_count", 0),
                    timestamp=frame.timestamp)
            except ValueError as e:
                logger.debug(f"[RUNTIME] Frame unreadable: {e}")
            self._last_luma = list(luma)

        faces = max(len(frame.faces), getattr(frame, "face_count", 0) or 0)
        signal = VisualSignal(
            faces_detected=faces,
            brightness=reading.brightness if reading else frame.brightness,
            motion_level=reading.motion if reading else (0.5 if frame.motion_detected else 0.0),
            sudden_motion=bool(reading and reading.sudden_motion),
            timestamp=frame.timestamp
        )
        
        if frame.faces:
            primary = frame.faces[0]
            signal.primary_face_x = primary.x
            signal.primary_face_y = primary.y
            signal.face_size = primary.width * primary.height
            signal.user_smiling = primary.has_smile
            signal.eye_contact = True
        elif faces:
            # A face found by the front camera is facing the phone.
            signal.eye_contact = True

        noticed = []
        if reading is not None:
            noticed = self.scene.observe(reading, genome.get("detail_orientation", 0.5))
            signal.objects_detected = self._learn_from_sight(reading, noticed, faces, genome)
        
        self.process_visual_gesture(signal)
        self._screen_call("on_seen", {
            "faces": faces,
            "brightness": signal.brightness,
            "sudden_motion": signal.sudden_motion,
            "noticed": list(noticed),
        })

    def _learn_from_sight(self, reading, noticed, faces, genome) -> list:
        """Queue what was seen for learning, the same way heard words are.

        A sighting is one appearance of a thing: a face that stays in view
        is one sighting, not one per frame, just as a word said once is one
        hearing. Sightings are counted at consolidation, and a thing seen
        often enough becomes a stable visual concept.
        """
        labels = list(noticed)
        if faces:
            labels.append("face_detected")
        if reading.motion >= 0.3:
            labels.append("motion_detected")
        now = reading.timestamp or time.time()
        for label in labels:
            last = self._last_sighting.get(label)
            self._last_sighting[label] = now
            if last is not None and now - last < SIGHTING_GAP:
                continue
            self.queue_evolution("vision", {
                "action": "sighting",
                "label": label,
                "features": list(reading.features),
            })
        for label in noticed:
            if self._should_ask_about(label, faces):
                self._ask_about(label)
                break
        return labels

    def _consolidate_word_sound(self, word: str, shape: str, intent: Optional[str]) -> bool:
        """Count one hearing of a word's sound shape, as words are counted.

        Each shape is a phonetic lexeme ("shape:ST-VL-AP" for "ball"). Its
        confidence is hearings / threshold, and it becomes stable at the
        threshold. Returns True when it just became stable.
        """
        audio = getattr(self.ai, "audio", None)
        lexemes = getattr(audio, "phonetic_lexemes", None) if audio is not None else None
        if lexemes is None or not shape:
            return False
        form = f"shape:{shape}"
        lexeme = lexemes.get(form)
        if lexeme is None:
            from .offline_ai_expression import PhoneticLexemeTemplate
            lexeme = lexemes[form] = PhoneticLexemeTemplate(form)
            lexeme.confidence = 0.0
        if word and word not in lexeme.associated_text_forms:
            lexeme.associated_text_forms.append(word)
        if intent:
            lexeme.intent_histogram[intent] += 1
        ledger = getattr(self.ai, "competency", None)
        if ledger is not None:
            became_stable = ledger.observe("audio", form)
            lexeme.confidence = ledger["audio"].confidence(form)
        else:
            threshold = stability_threshold(1.0)
            heard = sum(lexeme.intent_histogram.values()) or 1
            became_stable = heard == threshold
            lexeme.confidence = min(1.0, heard / threshold)
        lexeme.stability = lexeme.confidence
        return became_stable

    def _consolidate_sighting(self, update: dict) -> bool:
        """Count one sighting; promote the thing once it is stable.

        Returns True when the thing just became a stable visual concept.
        """
        vision = getattr(self.ai, "vision", None)
        label = update.get("label")
        if vision is None or not label:
            return False
        memory = getattr(vision, "concept_memory", None)
        features = update.get("features")
        if memory is not None and features:
            memory.record_percept(list(features), label)

        templates = getattr(vision, "percept_templates", None)
        template = None
        if templates is not None:
            template = templates.get(label)
            if template is None:
                from .offline_ai_expression import VisionPerceptTemplate
                template = templates[label] = VisionPerceptTemplate(label)
            template.usage_count += 1

        ledger = getattr(self.ai, "competency", None)
        if ledger is not None:
            became_stable = ledger.observe("visual", label)
            known = ledger["visual"].is_known(label)
            confidence = ledger["visual"].confidence(label)
            threshold = ledger["visual"].threshold
        else:
            threshold = stability_threshold(self._visual_gain())
            count = template.usage_count if template is not None else 1
            became_stable = count == threshold
            known = count >= threshold
            confidence = min(1.0, count / threshold)
        if template is not None:
            template.confidence = max(template.confidence, confidence) if known else confidence
            template.stability = confidence

        # A stable thing gets (or refines) its concept from the stored sightings.
        raw = getattr(memory, "raw_percepts", {}) if memory is not None else {}
        if known and hasattr(vision, "cluster_and_promote") and \
                (became_stable or len(raw.get(label, [])) >= threshold):
            try:
                vision.cluster_and_promote(label)
            except Exception as e:
                logger.debug(f"[RUNTIME] Visual promotion error: {e}")

        if became_stable:
            genome = self._visual_genome()
            if genome:
                step = 0.01 * self._visual_gain()
                genome["focus"] = min(1.0, float(genome.get("focus", 0.5)) + step)
                genome["detail_orientation"] = min(1.0, float(genome.get("detail_orientation", 0.5)) + step)
                if label == "motion_detected" or "movement" in label:
                    genome["motion_sensitivity"] = min(1.0, float(genome.get("motion_sensitivity", 0.5)) + step)
        return became_stable

    # ---- HEARING BEYOND WORDS ----

    def _hearing(self):
        return getattr(self.ai, "hearing", None) if self.ai else None

    def _on_quiet(self):
        """Nobody talked for a while: now and then, listen to the room."""
        hearing = self._hearing()
        if hearing is None or not self.listening_enabled:
            return
        if self.state in (AIRuntimeState.SPEAKING, AIRuntimeState.THINKING):
            return
        hearing.note_quiet()
        if not hearing.due():
            return
        try:
            started = self.audio.listen_to_room(BREAK_SECONDS, self._on_room_sound)
        except Exception as e:
            logger.debug(f"[RUNTIME] Room listening unavailable: {e}")
            started = False
        if started:
            hearing.start_break()

    def _on_room_sound(self, data):
        """A few seconds of the room: read it, react, queue it for learning."""
        hearing = self._hearing()
        if hearing is None:
            return
        hearing.end_break()
        if not data:
            return
        try:
            reading = hearing.hear(pcm16_to_floats(data))
        except Exception as e:
            logger.warning(f"[RUNTIME] Could not read room sound: {e}")
            return
        if reading is not None:
            self._learn_from_sound(reading)

    def _learn_from_sound(self, reading):
        """React to a sound now; learn it at consolidation, like a word."""
        logger.info(f"[RUNTIME] Heard {reading.word} ({reading.kind}) "
                    f"concepts={len(reading.concepts)} rhythm={reading.rhythm}")
        self.queue_evolution("audio", {
            "action": "sound",
            "kind": reading.kind,
            "concepts": list(reading.concepts),
            "rhythm": reading.rhythm,
            "features": list(reading.features),
        })
        mind = getattr(self.ai, "mind", None) if self.ai else None
        if mind is not None and (reading.is_music or reading.kind not in ("silence_like", "speech_like")):
            try:
                mind.observe_senses(heard=["music" if reading.is_music else str(reading.word)])
            except Exception:
                pass
        affect = getattr(self.ai, "affect", None) if self.ai else None
        gain = getattr(self._hearing(), "audio_gain", 1.0) or 1.0
        if affect is not None:
            try:
                if reading.is_music:
                    affect.valence = min(1.0, affect.valence + 0.04 * gain)
                    affect.arousal = min(1.0, affect.arousal + 0.03 * gain)
                elif reading.kind == "alarm_like":
                    affect.arousal = min(1.0, affect.arousal + 0.15)
            except Exception:
                pass
        self._screen_call("on_sound", {
            "kind": reading.kind,
            "word": reading.word,
            "music": reading.is_music,
            "loudness": reading.loudness,
            "gain": gain,
        })

    def _consolidate_sound(self, update: dict) -> int:
        """Count what was heard; returns how many sounds just became known."""
        ledger = getattr(self.ai, "competency", None)
        if ledger is None:
            return 0
        known = 0
        forms = [f"sound:{update.get('kind', 'silence_like')}"]
        forms += [c for c in update.get("concepts") or [] if c]
        if update.get("rhythm"):
            forms.append(update["rhythm"])
        for form in forms:
            if ledger.observe("audio", form):
                known += 1
        return known

    # ---- KNOWING VOICES ----

    def _hear_voice(self) -> Optional[dict]:
        """Read who said the line just heard, from its sound (Android 13+).

        The owner's voice is learned by recurrence (see
        NameLearningStore.observe_speaker_pcm); the sound itself is
        dropped after reading.
        """
        pcm = self._take_line_pcm()
        if not pcm:
            return None
        store = getattr(self, "name_store", None)
        ledger = getattr(self.ai, "competency", None) if self.ai else None
        threshold = ledger["audio"].threshold if ledger is not None else 5
        heard = None
        if store is not None:
            try:
                heard = store.observe_speaker_pcm(pcm, threshold=threshold)
            except Exception as e:
                logger.warning(f"[RUNTIME] Could not read the voice: {e}")
        if heard is None:
            try:
                from .agora_enrollment import extract_audio_features
                heard = {"speaker": "unknown", "status": "unknown", "confidence": 0.0,
                         "features": extract_audio_features(pcm), "became_recognized": False}
            except Exception:
                return None
        features = heard.get("features") or {}
        voice = {
            "speaker": heard.get("speaker", "unknown"),
            "status": heard.get("status", "unknown"),
            "confidence": heard.get("confidence", 0.0),
            "became_recognized": bool(heard.get("became_recognized")),
            "pitch": self._relative_pitch(features.get("pitch_hz")),
            "acoustic": {k: features[k] for k in
                         ("spectral_brightness", "stress_position", "rhythm_variation",
                          "voicing", "contour", "pitch_hz") if k in features},
        }
        self._learn_from_voice(voice)
        return voice

    def _relative_pitch(self, hz) -> Optional[float]:
        """Pitch against how this voice usually sounds (0.5 = as usual)."""
        try:
            hz = float(hz or 0.0)
        except (TypeError, ValueError):
            return None
        if hz <= 0:
            return None
        usual = getattr(self, "_usual_pitch", None) or hz
        self._usual_pitch = 0.9 * usual + 0.1 * hz
        return round(max(0.0, min(1.0, 0.5 + (hz - usual) / (usual * 0.6))), 3)

    def _learn_from_voice(self, voice: dict):
        """React to who is talking now; count the voice at consolidation."""
        speaker = voice.get("speaker", "unknown")
        logger.info(f"[RUNTIME] Voice: {speaker} ({voice.get('status')}, "
                    f"{voice.get('confidence')})")
        self.queue_evolution("audio", {"action": "voice", "speaker": speaker,
                                       "status": voice.get("status")})
        affect = getattr(self.ai, "affect", None) if self.ai else None
        if affect is not None:
            try:
                if speaker == "owner" and voice.get("status") == "validated":
                    affect.valence = min(1.0, affect.valence + 0.02)
                elif speaker == "unknown" and voice.get("status") == "unknown":
                    affect.arousal = min(1.0, affect.arousal + 0.05)
            except Exception:
                pass
        if speaker != "unknown":
            profiles = getattr(self.ai, "voice_profiles", None) if self.ai else None
            if profiles is not None:
                try:
                    profiles.identify_voice(speaker)
                except Exception as e:
                    logger.debug(f"[RUNTIME] Voice profile count failed: {e}")
        self._screen_call("on_voice", {k: voice.get(k) for k in
                                       ("speaker", "status", "became_recognized")})

    def _consolidate_voice(self, update: dict) -> bool:
        """A known voice heard again is counted in the audio competency."""
        ledger = getattr(self.ai, "competency", None)
        speaker = update.get("speaker")
        if ledger is None or not speaker or speaker == "unknown":
            return False
        return ledger.observe("audio", f"voice:{speaker}")

    # ---- INTRODUCTIONS: OTHER VOICES, WITH THEIR PERMISSION ----

    def _peek_line_pcm(self) -> Optional[bytes]:
        """The sound of the line just heard, kept until the line is handled."""
        held = getattr(self, "_held_pcm", None)
        if held is None:
            take = getattr(self.audio, "take_utterance_pcm", None)
            held = (take() if callable(take) else None) or b""
            self._held_pcm = held
        return held or None

    def _take_line_pcm(self) -> Optional[bytes]:
        pcm = self._peek_line_pcm()
        self._held_pcm = None
        return pcm

    def _can_hear_voices(self) -> bool:
        """Whether this phone hands Agora the sound of what it hears."""
        if getattr(self, "name_store", None) is None:
            return False
        if not callable(getattr(self.audio, "take_utterance_pcm", None)):
            return False
        feed = getattr(getattr(self.audio, "recognizer", None), "feed", None)
        return bool(getattr(feed, "usable", True)) if feed is not None else True

    def _speaker_of_line(self, heard: bool) -> Optional[str]:
        """"owner", another known name, "unknown", or None (typed or no sound)."""
        if not heard:
            return None
        store = getattr(self, "name_store", None)
        pcm = self._peek_line_pcm()
        if store is None or not pcm:
            return None
        try:
            return store.who_spoke(pcm)
        except Exception as e:
            logger.debug(f"[RUNTIME] Could not tell who spoke: {e}")
            return None

    def _say(self, reply: str):
        if self.state == AIRuntimeState.IDLE:
            self._transition_to(AIRuntimeState.LISTENING)
        self._transition_to(AIRuntimeState.THINKING)
        self.disable_listening(discard=True)
        self.on_response_ready(reply)

    def _keep_listening(self):
        self._held_pcm = None
        self._transition_to(AIRuntimeState.LISTENING)
        self.enable_listening()

    def _handle_introduction(self, text: str, heard: bool) -> bool:
        """Introductions, the introduced person's answers, and forgetting a voice.

        Returns True when the line was one of these and has been answered.
        """
        owner = self._owner_name()
        forget = find_forget_request(text, self.ai_name, owner)
        if forget and self._forget_voice(forget, heard):
            return True

        session = getattr(self, "_introduction", None)
        if session is not None and session.expired():
            session.clear_recordings()
            self._introduction = session = None
        if session is not None and self._continue_introduction(session, text, heard):
            return True

        if self.state == AIRuntimeState.IDLE:
            return False
        intro = find_introduction(text, self.ai_name, owner)
        if intro is None:
            return False
        # Only the owner introduces people; someone else saying "this is
        # Jo" is ordinary talk.
        if self._speaker_of_line(heard) not in (None, "owner"):
            return False
        if heard:
            self._hear_voice()          # the owner's line still counts for them
        return self._start_introduction(intro)

    def _start_introduction(self, intro) -> bool:
        store = getattr(self, "name_store", None)
        name = intro.name
        # Who was introduced goes into the shared mind, consent or not: knowing
        # "Kayla is your sister" is not learning Kayla's voice.
        mind = getattr(self.ai, "mind", None) if self.ai else None
        if mind is not None and name:
            try:
                mind.observe_person(name, getattr(intro, "relation", "") or "")
            except Exception as e:
                logger.warning(f"[RUNTIME] Mind could not keep the introduction: {e}")
        old = getattr(self, "_introduction", None)
        if old is not None:
            old.clear_recordings()
        self._introduction = None
        if not self._can_hear_voices():
            greeting = f"Nice to meet you, {name}!" if name else "Nice to meet you!"
            self._say(f"{greeting} I can't learn voices on this phone yet.")
            return True
        if name and store.speaker_label(name):
            self._say(f"Hi {name}! I already know your voice.")
            return True
        self._introduction = IntroductionSession(name, intro.relation)
        logger.info(f"[RUNTIME] Introduced: {name or intro.relation}")
        if not name:
            self._say("Hi! What's your name?")
        else:
            self._say(f"Hi {name}! Is it okay if I learn your voice, so I know you "
                      f"next time? {name}, you can tell me yes or no.")
        return True

    def _continue_introduction(self, session, text: str, heard: bool) -> bool:
        """The next line while an introduction is under way."""
        speaker = self._speaker_of_line(heard)
        owner = self._owner_name()
        name = session.name

        if cancels(text) and speaker in (None, "owner"):
            session.clear_recordings()
            self._introduction = None
            self._say("Okay, never mind.")
            return True

        if session.stage == "name":
            found = name_from_answer(re.sub(r"^\s*(?:her|his|their)\s+name(?:'s| is)\s+", "",
                                            text, flags=re.I), self.ai_name, owner)
            if not found:
                return False
            session.name = found
            session.touch()
            if self.name_store.speaker_label(found):
                self._introduction = None
                self._say(f"Hi {found}! I already know your voice.")
                return True
            session.stage = "consent"
            self._say(f"Nice to meet you, {found}! Is it okay if I learn your voice, "
                      f"so I know you next time?")
            return True

        if session.stage == "consent":
            yes, no = says_yes(text), says_no(text)
            if not (yes or no):
                return False
            if speaker == "unknown":
                session.touch()
                if no:
                    self._introduction = None
                    self._say(f"Okay, {name}. I won't learn your voice.")
                    return True
                session.stage = "recording"
                self._say(f"Thanks, {name}! Say your name for me, one time after "
                          f"another. I need to hear it {SAMPLES_NEEDED} times.")
                return True
            if speaker == "owner" and yes:
                session.touch()
                self._say(f"I need to hear that from {name}.")
                return True
            if speaker is None and yes:
                session.touch()
                self._say(f"{name}, say it out loud, so I can hear it's you."
                          if not heard else
                          f"I couldn't tell who said that. {name}, say it again?")
                return True
            return False

        # Recording the name, six times.
        if speaker == "owner":
            self._keep_listening()       # not a recording of the new person
            return True
        if speaker != "unknown":
            return False
        if says_no(text):
            session.clear_recordings()
            self._introduction = None
            self._say(f"Okay, {name}. I've let go of what I heard.")
            return True
        pcm = self._take_line_pcm()
        try:
            from .agora_enrollment import extract_audio_features
            features = extract_audio_features(pcm)
        except Exception:
            self._say(f"I didn't catch that. {name}, say your name again?")
            return True
        if not session.add_sample(pcm, features):
            self._say(f"That sounded like someone else. {name}, say your name again?")
            return True
        if not session.complete:
            self._say(f"That's {len(session.samples)}. Again, please.")
            return True
        return self._finish_introduction(session)

    def _finish_introduction(self, session) -> bool:
        name = session.name
        self._introduction = None
        try:
            self.name_store.add_consented_other_speaker(name, list(session.samples))
        except Exception as e:
            logger.warning(f"[RUNTIME] Could not keep {name}'s voice: {e}")
            session.clear_recordings()
            self._say(f"Sorry, {name}, I couldn't keep that.")
            return True
        session.clear_recordings()      # only the features are kept
        profiles = getattr(self.ai, "voice_profiles", None) if self.ai else None
        if profiles is not None:
            try:
                profiles.identify_voice(name)
            except Exception:
                pass
        self._screen_call("on_voice", {"speaker": name, "status": "provisional",
                                       "became_recognized": True})
        self._say(f"Got it, {name}. I'll know your voice now.")
        return True

    def _forget_voice(self, request, heard: bool) -> bool:
        """"forget my voice" from that person, or "forget Jo's voice"."""
        store = getattr(self, "name_store", None)
        if store is None:
            return False
        kind, name = request
        speaker = self._speaker_of_line(heard)
        if kind == "self":
            if speaker in (None, "owner", "unknown"):
                return False
            label = speaker
        else:
            # The owner, or that person, may ask.
            label = store.speaker_label(name)
            if speaker not in (None, "owner") and speaker != label:
                return False
            if label is None:
                self._say(f"I don't know {name}'s voice.")
                return True
        self._held_pcm = None
        if not store.forget_speaker(label):
            return False
        ledger = getattr(self.ai, "competency", None) if self.ai else None
        if ledger is not None:
            try:
                audio = ledger["audio"]
                audio.counts.pop(f"voice:{label}", None)
                audio.stable.discard(f"voice:{label}")
            except Exception:
                pass
        profiles = getattr(self.ai, "voice_profiles", None) if self.ai else None
        if profiles is not None:
            getattr(profiles, "profiles", {}).pop(label, None)
        logger.info(f"[RUNTIME] Forgot {label}'s voice")
        self._say(f"Okay, {label}. I've forgotten your voice." if kind == "self"
                  else f"Okay. I've forgotten {label}'s voice.")
        return True

    # ---- NAMING WHAT IT SEES ----

    def _namer(self):
        return getattr(self.ai, "namer", None) if self.ai else None

    def _recognised(self, label: str) -> bool:
        """Seen often enough to be the same thing again (counting this session)."""
        ledger = getattr(self.ai, "competency", None) if self.ai else None
        if ledger is None:
            return False
        visual = ledger["visual"]
        if visual.is_known(label):
            return True
        pending = sum(1 for u in self._evolution_queue.get("vision", [])
                      if u.get("action") == "sighting" and u.get("label") == label)
        return visual.counts.get(label, 0) + pending >= visual.threshold

    def _should_ask_about(self, label: str, faces: int) -> bool:
        namer = self._namer()
        if namer is None or getattr(self, "vision", None) is None:
            return False
        if self.state != AIRuntimeState.LISTENING or self.speech_in_progress:
            return False
        someone = bool(faces) or bool(getattr(self.scene, "person_present", False))
        return namer.should_ask(label, self._recognised(label), someone)

    def _ask_about(self, label: str) -> bool:
        """Take a snapshot and ask what the thing is (or check a looked-up guess)."""
        request = getattr(getattr(self, "vision", None), "request_snapshot", None)
        if request is None:
            return False
        try:
            return bool(request(lambda snap, l=label: self._on_snapshot(l, snap)))
        except Exception as e:
            logger.debug(f"[RUNTIME] Snapshot request failed: {e}")
            return False

    def _on_snapshot(self, label: str, snapshot):
        if snapshot is None or self.state != AIRuntimeState.LISTENING:
            return
        lookup = getattr(self.ai, "object_lookup", None) if self.ai else None
        if lookup is not None and lookup.configured:
            def work():
                guess = None
                try:
                    guess = lookup.identify(snapshot)
                except Exception as e:
                    logger.warning(f"[RUNTIME] Lookup failed: {e}")
                try:
                    from jnius import detach
                    detach()
                except Exception:
                    pass
                schedule_once(lambda dt=None: self._put_question(label, snapshot, guess), 0)
            threading.Thread(target=work, daemon=True).start()
            return
        self._put_question(label, snapshot, None)

    def _put_question(self, label: str, snapshot, guess):
        namer = self._namer()
        if namer is None or self.state != AIRuntimeState.LISTENING:
            return
        name, source = (guess[0], guess[2]) if guess else (None, "")
        question = namer.ask(label, snapshot, guess=name, guess_source=source)
        logger.info(f"[RUNTIME] Asking about {label}: {question.text}")
        self._screen_call("on_snapshot_question", {
            "label": label,
            "question": question.text,
            "snapshot": snapshot,
            "box": snapshot.box,
            "guess": name,
        })
        self._transition_to(AIRuntimeState.THINKING)
        self.disable_listening(discard=True)
        self.on_response_ready(question.text)

    def _answer_naming(self, text: str) -> bool:
        """Take the owner's reply to "What is this?" as the thing's name."""
        namer = self._namer()
        if namer is None or namer.pending is None:
            return False
        answer = namer.answer(text)
        if answer is None:
            return False
        if answer.declined:
            reply = "Okay, never mind."
        else:
            namer_fn = getattr(self.ai, "name_seen_thing", None)
            if callable(namer_fn):
                try:
                    namer_fn(answer.label, answer.name, answer.source)
                except Exception as e:
                    logger.warning(f"[RUNTIME] Could not keep the name: {e}")
            reply = f"{with_article(answer.name).capitalize()}. Got it."
        if self.state == AIRuntimeState.IDLE:
            # An introvert rested after asking; the answer wakes it to reply.
            self._transition_to(AIRuntimeState.LISTENING)
        self._transition_to(AIRuntimeState.THINKING)
        self.disable_listening(discard=True)
        self.on_response_ready(reply)
        return True

    def sense_state(self) -> Dict[str, Dict[str, Any]]:
        """How each of Agora's organs is doing right now, for its sense of itself
        (engine/agora_selfmodel.py): on or off, and why, read off the camera and the
        microphone as they are. States only; nothing seen or heard."""
        out: Dict[str, Dict[str, Any]] = {}
        vision = self.vision
        if vision is None:
            out["see"] = {"on": False, "why": "this build has no camera"}
        else:
            try:
                cam = (vision.get_summary() or {}).get("camera", {})
                active = bool(vision.is_active())
            except Exception:
                cam, active = {}, False
            seen = {"on": active, "why": "" if active else (
                cam.get("problem") or f"the camera is {str(cam.get('state', 'off')).lower()}")}
            last = getattr(self.scene, "last", None)
            if active and last is not None and \
                    time.time() - (getattr(last, "timestamp", 0) or 0) <= LIVE_FRAME_SECONDS:
                seen["faces"] = int(getattr(last, "face_count", 0) or 0)
            out["see"] = seen
        audio = self.audio
        if audio is None:
            out["hear"] = {"on": False, "why": "the microphone isn't set up"}
            out["speak"] = {"on": False, "why": "the voice isn't set up"}
        else:
            def _problem(name):
                p = getattr(audio, name, None)
                try:
                    return p() if callable(p) else p
                except Exception:
                    return None
            heard = _problem("listen_problem")
            spoke = _problem("speak_problem")
            out["hear"] = {"on": not heard, "why": str(heard or "")}
            out["speak"] = {"on": not spoke, "why": str(spoke or "")}
        return out

    def senses_status(self) -> List[str]:
        """How the camera and microphone are doing, in plain lines, for the exported log
        (Sir, Dec 14: is the camera seeing anything, is the mic clipping). Counts and
        states only; nothing seen or heard."""
        lines = []
        vision = self.vision
        if vision is None:
            lines.append("Camera: off in this build")
        else:
            try:
                cam = (vision.get_summary() or {}).get("camera", {})
            except Exception:
                cam = {}
            state = cam.get("state", "unknown")
            lines.append(f"Camera: {state}, {cam.get('frame_count', 0)} frames read since it "
                         f"started, active {bool(vision.is_active())}")
            if cam.get("reached") or cam.get("problem"):
                # How far it got and what stopped it (Sir's Dec 16 log: ERROR, no reason).
                line = f"Camera got as far as: {cam.get('reached') or 'unknown'}"
                if cam.get("problem"):
                    line += f"; last problem: {cam['problem']}"
                if cam.get("reopen_tries"):
                    line += f"; reopen tries so far: {cam['reopen_tries']}"
                lines.append(line)
            last = getattr(self.scene, "last", None)
            if last is not None:
                age = time.time() - (getattr(last, "timestamp", 0) or 0)
                lines.append(f"Last frame: {age:.0f} s ago, {getattr(last, 'face_count', 0)} "
                             f"face(s), brightness {getattr(last, 'brightness', 0):.2f}, "
                             f"mostly {getattr(last, 'color', '') or 'no colour'}")
            else:
                lines.append("Last frame: none has reached the companion yet")
        rec = getattr(self.audio, "recognizer", None)
        feed = getattr(rec, "feed", None) if rec is not None else None
        if feed is not None:
            mode = ("own recording handed to the recognizer" if feed.usable else
                    "recognizer uses the microphone directly" +
                    (" (own recording switched off)" if feed.failed else ""))
            lines.append(f"Microphone: {mode}; {feed.sessions_with_results} heard results")
            if feed.failed and getattr(feed, "failed_why", ""):
                lines.append(f"Own recording switched off because {feed.failed_why}")
        problem = getattr(self.audio, "listen_problem", None)
        try:
            problem = problem() if callable(problem) else problem
        except Exception:
            problem = None
        if problem:
            lines.append(f"Microphone problem: {problem}")
        return lines

    def _visual_context(self) -> Optional[dict]:
        """What was seen in the last few seconds, for grounding words."""
        genome = self._visual_genome()
        recent = self.scene.recent_percepts(focus=genome.get("focus", 0.5))
        context = {}
        if recent:
            context["objects"] = recent
            context["source"] = "camera"
        # the frame's plain features, for the gist Agora keeps of what it sees: light,
        # colour and an 8 by 6 grid of light and dark. Folded into an average and let go.
        # Passed whenever the camera showed a frame lately, not only when something new
        # stood out, so a steady scene (the owner's face, the room) is still seen (Sir's
        # log, Dec 14).
        last_frame = getattr(self.scene, "last", None)
        if last_frame is not None and getattr(last_frame, "features", None) \
                and time.time() - (getattr(last_frame, "timestamp", 0) or 0) <= LIVE_FRAME_SECONDS:
            context["frame"] = {"brightness": last_frame.brightness,
                                "rgb": list(last_frame.rgb),
                                "color": getattr(last_frame, "color", ""),
                                "layout": list(last_frame.features[:48]),
                                "faces": int(getattr(last_frame, "face_count", 0) or 0)}
        hearing = self._hearing()
        sound = hearing.recent_sound() if hearing is not None else None
        if sound is not None:
            context["sounds"] = [sound.word]
        # For the concept map: the last listening break, quiet included, as plain words,
        # how loud, whether it had a beat and its 20 summary numbers (loudness, pitch, pace,
        # tone, notes), folded into the gist and let go. Never the sound itself.
        last = getattr(hearing, "last_reading", None) if hearing is not None else None
        if last is not None and time.time() - getattr(hearing, "last_heard_at", 0.0) <= 30.0:
            context["sound"] = {"kind": last.kind, "loudness": last.loudness,
                                "rhythm": bool(last.rhythm),
                                "features": list(getattr(last, "features", []) or [])}
        return context or None
    
    # ========================================================================
    # INPUT PROCESSING
    # ========================================================================
    
    def _process_text_input(self, text: str, heard: bool = False) -> None:
        """Process text input. heard is True for speech, False when typed."""
        normalized = text.lower().strip()
        self._last_owner_time = time.time()

        # Resting (IDLE) is not deafness. Typed words are always meant for
        # the companion, and spoken words are when they call it by a wake
        # phrase or its name ("hey Poedex, what's my battery"): it wakes
        # quietly and answers what followed, the way assistants with a wake
        # word take the request in the same breath. A bare call ("hey
        # Poedex") still summons. Room talk that calls nobody stays unheard.
        if self.state == AIRuntimeState.IDLE:
            if self._check_control_phrases(normalized):
                return
            rest = self._addressed_rest(text)
            if heard and rest is None:
                # An answer to "What is this?" or a name's spelling still
                # counts after an introvert rested (see _answer_naming).
                if self._learn_pronunciation(text):
                    return
                self._answer_naming(text)
                return
            self._wake_quietly()
            if heard and rest:
                text, normalized = rest, rest.lower().strip()

        if self._learn_pronunciation(text):
            return
        
        # An answer to "What is this?" counts even if Agora went quiet after
        # asking, and before wake words ("okay, it's a mug" is an answer).
        if self._answer_naming(text):
            return

        # Someone being introduced, their answer, or a request to forget a
        # voice. Comes before wake words: "okay" can be a yes.
        self._held_pcm = None
        if self._handle_introduction(text, heard):
            return

        if self._check_control_phrases(normalized):
            return

        if self.state == AIRuntimeState.IDLE:
            return
        
        self._process_user_input(text, heard=heard)
    
    # ---- NAME PRONUNCIATION ----

    def _owner_name(self) -> str:
        return getattr(self.ai, "user_name", "") if self.ai else ""

    def _learn_pronunciation(self, text: str) -> bool:
        """Learn how a name sounds from the owner's words.

        Returns True when the owner explicitly taught a pronunciation and
        Agora has answered it, so the line is not processed further.
        """
        lesson = find_pronunciation_lesson(text, self._owner_name(), self.ai_name)
        if not lesson:
            return False
        target, spelling, explicit = lesson
        if self.name_store is not None:
            try:
                self.name_store.set_spoken_form(target, spelling)
            except Exception as e:
                logger.warning(f"[RUNTIME] Could not save pronunciation: {e}")
                return False
        else:
            # No local store (tests, legacy accounts): keep it for this run.
            typed = self._owner_name() if target == "user_name" else self.ai_name
            if typed:
                self._session_pronunciations[typed] = spelling
        logger.info(f"[RUNTIME] Learned how to say {target}: {spelling}")
        if not explicit or self.state == AIRuntimeState.IDLE:
            return False
        if target == "user_name":
            reply = f"Got it, {self._owner_name() or spelling}."
        else:
            reply = f"Got it, I'm {self.ai_name or spelling}."
        self._transition_to(AIRuntimeState.THINKING)
        self.disable_listening(discard=True)
        self.on_response_ready(reply)
        return True

    def spoken_text(self, text: str) -> str:
        """The text as the phone voice should say it (learned name sounds)."""
        names = dict(getattr(self, "_session_pronunciations", {}))
        if self.name_store is not None:
            try:
                names.update(self.name_store.spoken_forms())
            except Exception:
                pass
        return apply_pronunciations(text, names)

    def set_birth_voice(self, profile) -> None:
        """Speak with the voice this companion was born with."""
        self.birth_voice = dict(profile) if profile else None
        if self.birth_voice and hasattr(self.audio, "choose_voice"):
            try:
                self.audio.choose_voice(float(self.birth_voice.get("timbre", 0.0)))
            except Exception as e:
                logger.warning(f"[RUNTIME] Could not choose the birth voice: {e}")

    # ------------------------------------------------------------------ voice lab
    def set_voice_lab(self, lab, admin: bool = False) -> None:
        """Attach the voice lab. It is the admin account's (Sir, Dec 14); for any other
        account it is not attached, and the birth voice speaks as before."""
        self.voice_lab = lab if (lab is not None and admin) else None
        self.apply_voice_lab()

    def apply_voice_lab(self) -> None:
        """Put the lab's phone voice and gender in place after a change."""
        lab = getattr(self, "voice_lab", None)
        active = lab is not None and lab.enabled
        if hasattr(self.audio, "choose_voice_name"):
            try:
                self.audio.choose_voice_name(lab.voice_name if active else None)
            except Exception as e:
                logger.debug(f"[RUNTIME] Voice choice not applied: {e}")
        map_talk = getattr(self.ai, "map_talk", None) if self.ai else None
        if map_talk is not None:
            map_talk.gender = lab.gender if lab is not None else "unset"

    def _mood(self):
        affect = getattr(self.ai, "affect", None) if self.ai else None
        valence = getattr(affect, "valence", 0.0) if affect is not None else 0.0
        arousal = getattr(affect, "arousal", 0.4) if affect is not None else 0.4
        return valence, arousal

    def _genome_modulation(self):
        if self.ai is not None and getattr(self.ai, "governor", None):
            try:
                return self.ai.governor.get_personalized_parameters().get("voice_gnome")
            except Exception:
                return None
        return None

    def preview_voice(self, text: str, genes=None, on_complete: Callable = None) -> bool:
        """Say a line with the lab's voice, or with trial genes (a bred variant),
        without changing the lab. Admin only; False when there is no lab."""
        lab = getattr(self, "voice_lab", None)
        if lab is None or not text:
            return False
        valence, arousal = self._mood()
        plan = lab.plan(birth=getattr(self, "birth_voice", None),
                        modulation=self._genome_modulation(), valence=valence,
                        arousal=arousal, genes=genes)
        params = VoiceParams(pitch=plan.pitch, rate=plan.rate, mix=plan.mix)
        try:
            self.audio.speak(self.spoken_text(text), params=params,
                             on_complete=on_complete)
        except Exception as e:
            logger.warning(f"[RUNTIME] Voice preview failed: {e}")
            return False
        return True

    def voice_status(self) -> List[str]:
        """The voice as it stands, for the exported log."""
        birth = getattr(self, "birth_voice", None) or {}
        lines = [f"Birth voice: pitch {birth.get('pitch', '?')}, rate {birth.get('rate', '?')}, "
                 f"timbre {birth.get('timbre', '?')} (fixed at birth)."]
        genome = self._genome_modulation() or {}
        if genome:
            lines.append("Learned voice genome: " + ", ".join(
                f"{k} {float(v):.2f}" for k, v in sorted(genome.items())
                if isinstance(v, (int, float))) + ".")
        if getattr(self, "voice_lab", None) is not None:
            lines += self.voice_lab.summary_lines(birth=birth, modulation=genome)
        else:
            lines.append("Voice lab: not in use on this account.")
        status = getattr(self.audio, "voice_status", None)
        if callable(status):
            try:
                st = status()
                lines.append(f"Phone voice in use: {st.get('voice') or 'the default'}; "
                             f"lines through the mix chain: {st.get('mixed_lines', 0)}, "
                             f"plain fallbacks: {st.get('mix_fallbacks', 0)}.")
            except Exception:
                pass
        return lines

    def _voice_params(self, modulation=None) -> VoiceParams:
        """Phone voice settings from the voice genome and the current mood, and the
        voice lab's layer on the admin account."""
        valence, arousal = self._mood()
        if modulation is None:
            modulation = self._genome_modulation()
        lab = getattr(self, "voice_lab", None)
        if lab is not None and lab.enabled:
            try:
                plan = lab.plan(birth=getattr(self, "birth_voice", None),
                                modulation=modulation, valence=valence, arousal=arousal)
                return VoiceParams(pitch=plan.pitch, rate=plan.rate, mix=plan.mix)
            except Exception as e:
                logger.warning(f"[RUNTIME] Voice lab plan failed, using the birth voice: {e}")
        try:
            pitch, rate = voice_settings(modulation, valence, arousal,
                                         birth=getattr(self, "birth_voice", None))
        except Exception:
            pitch, rate = 1.0, 0.92
        return VoiceParams(pitch=pitch, rate=rate)

    # Words around a command that don't change it ("okay bye Poedex", "thanks,
    # that's all for now").
    CONTROL_FILLERS = frozenset({"please", "now", "ok", "okay", "so", "well", "um",
                                 "uh", "oh", "thanks", "thank", "you", "for", "then",
                                 "just", "alright", "all", "right"})
    # Leading sounds before a call ("oh hey Poedex").
    CALL_LEAD_INS = frozenset({"oh", "um", "uh", "so", "well"})
    # Farewells said as a whole, beside the configured dismiss phrases.
    FAREWELLS = frozenset({"go to sleep", "go rest", "good night", "goodnight",
                           "talk to you later", "see you later", "bye bye",
                           "see ya", "see you tomorrow", "that's all"})

    @staticmethod
    def _words(text: str) -> List[str]:
        return re.findall(r"[a-z0-9']+", (text or "").lower().replace("’", "'"))

    def _addressed_rest(self, text: str) -> Optional[str]:
        """What follows a call to the companion, or None if nobody called it.

        A call is a wake phrase at the start of what was said ("hey ...",
        "come on ...") or the companion's own name anywhere as a whole word.
        Whole words only: "do you know" holds no "ko", "interesting" no "rest".
        The rest keeps its own spelling, so names said after a call survive.
        """
        name = (getattr(self, "ai_name", "") or "").lower()
        tokens = re.findall(r"[A-Za-z0-9'’]+|[^A-Za-z0-9'’\s]+", text or "")
        words = [t.lower().replace("’", "'") for t in tokens]
        is_word = [bool(re.match(r"[a-z0-9']", w)) for w in words]
        word_at = [i for i, ok in enumerate(is_word) if ok]
        if not word_at:
            return None
        drop = set()
        k = 0
        while k < len(word_at) and words[word_at[k]] in OfflineAIRuntime.CALL_LEAD_INS:
            k += 1
        called = False
        for phrase in getattr(self, "wake_phrases", []) or []:
            ptoks = OfflineAIRuntime._words(phrase)
            at = word_at[k:k + len(ptoks)]
            if ptoks and [words[i] for i in at] == ptoks:
                called = True
                drop.update(word_at[:k])
                drop.update(at)
                break
        if name:
            name_toks = OfflineAIRuntime._words(name)
            for j in range(len(word_at) - len(name_toks) + 1):
                at = word_at[j:j + len(name_toks)]
                if [words[i] for i in at] == name_toks:
                    called = True
                    drop.update(at)
        if not called:
            return None
        kept = [t for i, t in enumerate(tokens) if i not in drop]
        rest = ""
        for t in kept:
            if re.match(r"[A-Za-z0-9'’]", t):
                rest = f"{rest} {t}" if rest else t
            elif rest:
                rest += t
        return rest.strip(" ,.!?;:-") or ""

    def _wake_quietly(self) -> None:
        """Wake from rest to take what was just said, without the summon's intro."""
        self._transition_to(AIRuntimeState.LISTENING)
        try:
            self._request_audio_focus()
        except Exception as e:
            logger.debug(f"[RUNTIME] Audio focus on wake: {e}")
        vision = getattr(self, "vision", None)
        if vision is not None and not vision.is_active():
            try:
                vision.start()
            except Exception as e:
                logger.debug(f"[RUNTIME] Vision on wake: {e}")
        self._last_interaction_time = time.time()

    def _check_control_phrases(self, text: str) -> bool:
        """Wake and dismiss commands, read as whole words and whole commands.

        Before, any wake or dismiss phrase found inside a sentence counted:
        "interesting" dismissed the companion ("rest"), "I'll do it later"
        and "I can't sleep" did too, and "do you know" woke it ("ko"). A call
        that only calls ("hey Poedex") summons a resting companion; a
        dismissal is a farewell said on its own, around the name and fillers
        ("okay bye Poedex", "that's all for now"), never one word inside a
        longer thought.
        """
        state = getattr(self, "state", None)
        if state == AIRuntimeState.IDLE:
            rest = OfflineAIRuntime._addressed_rest(self, text)
            if rest is not None and not [w for w in OfflineAIRuntime._words(rest)
                                         if w not in OfflineAIRuntime.CONTROL_FILLERS]:
                self.summon(text)
                return True
            return False

        name = OfflineAIRuntime._words(getattr(self, "ai_name", "") or "")
        words = [w for w in OfflineAIRuntime._words(text) if w not in name]
        fillers = OfflineAIRuntime.CONTROL_FILLERS
        farewells = {tuple(OfflineAIRuntime._words(p))
                     for p in getattr(self, "dismiss_phrases", []) or []}
        farewells |= {tuple(p.split()) for p in OfflineAIRuntime.FAREWELLS}
        # A farewell counts when everything said around it is filler:
        # "okay bye", "that's all for now", "thanks, goodbye".
        for phrase in farewells:
            n = len(phrase)
            for i in range(len(words) - n + 1):
                if tuple(words[i:i + n]) == phrase and all(
                        w in fillers for w in words[:i] + words[i + n:]):
                    self.dismiss()
                    return True
        return False

    def _process_user_input(self, text: str, heard: bool = False) -> None:
        """Process user input through AI, with what was heard and seen."""
        self._transition_to(AIRuntimeState.THINKING)
        self.disable_listening(discard=True)
        
        if not self.ai or not hasattr(self.ai, 'process_input'):
            self.on_response_ready(f"I heard: {text}")
            return
        
        try:
            prosody = None
            if heard:
                prosody = getattr(self.audio, "last_prosody", None)
                try:
                    self.audio.last_prosody = None
                except Exception:
                    pass
            voice = self._hear_voice() if heard else None
            extra = {"visual_context": self._visual_context()}
            if prosody or voice:
                prosody = prosody or {}
                pitch = voice.get("pitch") if voice else None
                extra["audio_metadata"] = {
                    # Measured from the sound when Agora has it, else neutral.
                    "pitch": pitch if pitch is not None else 0.5,
                    "tempo": prosody.get("tempo", 0.5),
                    "volume": prosody.get("volume", 0.5),
                }
                if prosody:
                    self._screen_call("on_heard", dict(prosody))
            analysis = self._call_process_input(text, extra)
            
            if analysis.get("ignored"):
                self._transition_to(AIRuntimeState.LISTENING)
                self.enable_listening()
                return

            intent = analysis.get("language", {}).get("intent")
            if intent:
                self._screen_call("on_intent", intent)
            if heard:
                self._learn_heard_line(text, intent, prosody, voice)
            
            self._generate_response(analysis)
        except Exception as e:
            logger.error(f"[RUNTIME] Processing error: {e}")
            self._transition_to(AIRuntimeState.LISTENING)
            self.enable_listening()

    def _call_process_input(self, text: str, extra: dict) -> dict:
        """Call the AI's process_input with the extras it accepts."""
        if self._input_params is None:
            try:
                params = inspect.signature(self.ai.process_input).parameters
                takes_any = any(p.kind == p.VAR_KEYWORD for p in params.values())
                self._input_params = None if takes_any else set(params)
            except (TypeError, ValueError):
                self._input_params = set()
            if self._input_params is None:
                self._input_params = {"*"}
        if "*" in self._input_params:
            kwargs = {k: v for k, v in extra.items() if v is not None}
        else:
            kwargs = {k: v for k, v in extra.items() if v is not None and k in self._input_params}
        return self.ai.process_input(text, **kwargs)

    def _learn_heard_line(self, text: str, intent: Optional[str], prosody: Optional[dict],
                          voice: Optional[dict] = None):
        """Queue a heard line for phonetic learning.

        The shape comes from the words heard, plus the loudness and pace
        that were really measured, and (Android 13+) how the line actually
        sounded: brightness, voicing, stress, rhythm, pitch contour.
        """
        signature = utterance_signature(text)
        if not signature or not intent:
            return
        features = {"phonetic_signature": signature, "source": "heard_words"}
        if prosody:
            features["prosody"] = {k: prosody[k] for k in ("volume", "tempo", "emphasis")
                                   if k in prosody}
        if voice and voice.get("acoustic"):
            acoustic = dict(voice["acoustic"])
            features["acoustic"] = acoustic
            features["source"] = "heard_sound"
            # How the line sounded joins the sound concepts, bound to its words
            # (centred so similar-sounding lines cluster and others do not).
            pitch = float(acoustic.get("pitch_hz") or 0.0)
            features["acoustic_vector"] = [
                round(float(acoustic.get(k, 0.5)) - 0.5, 4) for k in
                ("spectral_brightness", "stress_position", "rhythm_variation",
                 "voicing", "contour")
            ] + [round(max(0.0, min(1.0, (pitch - 75.0) / 325.0)) - 0.5, 4) if pitch else 0.0]
            features["category"] = "speech_like"
        self.queue_evolution("audio", {
            "features": features,
            "text": text,
            "intent": intent,
            "word_shapes": word_shapes(text),
        })
    
    def _generate_response(self, analysis: dict) -> None:
        """Generate response."""
        try:
            intent = analysis.get('language', {}).get('intent', 'INFORM')
            user_input = analysis.get('user_input', '')
            
            if hasattr(self.ai, '_get_contextual_response'):
                content = self.ai._get_contextual_response(intent, user_input)
            else:
                content = "I understand."
            
            voice = None
            if hasattr(self.ai, 'generate_response'):
                response = self.ai.generate_response(analysis, content)
                if isinstance(response, dict):
                    text = response.get("text", content)
                    voice = response.get("voice_modulation")
                else:
                    text = str(response)
            else:
                text = content
            
            # The voice genome's modulation for this line shapes how it sounds.
            self._pending_voice = voice
            self.on_response_ready(text)
        except Exception as e:
            logger.error(f"[RUNTIME] Response error: {e}")
            self._transition_to(AIRuntimeState.LISTENING)
            self.enable_listening()
    
    def on_response_ready(self, text: str) -> None:
        """Response ready."""
        if not text:
            self._transition_to(AIRuntimeState.LISTENING)
            self.enable_listening()
            return
        
        self._transition_to(AIRuntimeState.SPEAKING)
        self.speech_in_progress = True
        self.ui.set_speaking(text)
        
        phoneme_cb = self.process_tts_phoneme
        voice, self._pending_voice = self._pending_voice, None
        self._speak_text(text, phoneme_cb=phoneme_cb, voice=voice)
    
    def on_speech_complete(self) -> None:
        """Speech complete - mode-based next state."""
        self.speech_in_progress = False
        self._last_interaction_time = time.time()  # Reset interaction timer

        if self.mode == InteractionMode.EXTROVERT:
            # Extrovert stays listening (will idle after longer timeout)
            self._transition_to(AIRuntimeState.LISTENING)
            self.enable_listening()
        else:
            # Introvert collapses to its bubble but keeps listening for the
            # owner's next words; it rests (IDLE) after its own shorter
            # silence, _introvert_idle_timeout, in _check_idle_timeout. Going
            # IDLE here dropped every message after the first reply (Dec 19
            # whole-app drive: one answer, then silence).
            self._transition_to(AIRuntimeState.LISTENING)
            self.ui.set_idle(is_introvert=True)
            self.enable_listening()
    
    # ========================================================================
    # AUDIO CONTROL
    # ========================================================================
    
    def _audio_can(self, ability: str) -> bool:
        """Ask the audio engine for one ability (speak or listen).

        Speaking must not wait on the microphone and listening must not wait
        on the voice, so each is checked on its own. Engines without the
        split fall back to the combined is_ready.
        """
        value = getattr(self.audio, ability, None)
        if value is None:
            return bool(self.audio.is_ready)
        return bool(value)

    @property
    def listen_problem(self):
        """Why listening is unavailable, in plain words, when known."""
        return getattr(self.audio, "listen_problem", None)

    def enable_listening(self) -> bool:
        """Enable listening."""
        if not self._audio_can("can_listen"):
            return False
        
        if not self.listening_enabled:
            started = self.audio.start_listening(continuous=True)
            if started is False:
                return False
            self.listening_enabled = True
        
        return True
    
    def disable_listening(self, discard: bool = False, keep_mic: Optional[bool] = None) -> bool:
        """Disable listening. discard=True drops words half-heard (before speaking), and
        then keeps Agora's own recording running, muted, so listening comes back without
        clipping the owner's first words (Sir's log, Dec 14). keep_mic=False lets go of the
        microphone (the app going to the background)."""
        keep = discard if keep_mic is None else keep_mic
        if self.listening_enabled:
            try:
                self.audio.stop_listening(discard=discard, keep_mic=keep)
            except TypeError:
                try:
                    self.audio.stop_listening(discard=discard)
                except TypeError:
                    self.audio.stop_listening()
            self.listening_enabled = False
        return True
    
    def _speak_text(self, text: str, on_complete: Callable = None, phoneme_cb = None,
                    voice=None):
        """Speak text with lip sync."""
        if not text:
            if on_complete:
                on_complete()
            return
        
        logger.info(f"[RUNTIME] Speaking: {text[:50]}...")
        can_speak = self._audio_can("can_speak")
        logger.info(f"[RUNTIME] Voice available: {can_speak}")
        
        # CRITICAL: Don't try to speak if the voice is unavailable - prevents crash
        if not can_speak:
            logger.warning("[RUNTIME] Voice unavailable, skipping speech")
            if on_complete:
                on_complete()
            return

        face = getattr(self.ai, "creative_face", None) if self.ai else None
        if face is not None and hasattr(face, "on_ai_speaking_start"):
            try:
                face.on_ai_speaking_start(text)
            except Exception as e:
                logger.debug(f"[RUNTIME] Face speaking reaction error: {e}")
        user_complete = on_complete

        def on_complete():
            self._screen_call("on_ai_speaking_end")
            if face is not None and hasattr(face, "on_ai_speaking_end"):
                try:
                    face.on_ai_speaking_end()
                except Exception as e:
                    logger.debug(f"[RUNTIME] Face speaking-end reaction error: {e}")
            if user_complete:
                user_complete()
        
        was_listening = self.listening_enabled
        self.disable_listening(discard=True)
        
        def _phoneme_wrapper(phoneme):
            self._screen_call("on_tts_phoneme", phoneme)
            try:
                if phoneme_cb:
                    phoneme_cb(phoneme)
            except Exception as e:
                logger.debug(f"[RUNTIME] Phoneme callback error: {e}")
        
        def _on_done():
            try:
                if on_complete:
                    on_complete()
                if was_listening and self.state != AIRuntimeState.IDLE:
                    schedule_once(lambda: self.enable_listening(), ECHO_TAIL_SECONDS)
            except Exception as e:
                logger.error(f"[RUNTIME] Speak done callback error: {e}")
        
        try:
            self.audio.speak(self.spoken_text(text), params=self._voice_params(voice),
                             phoneme_cb=_phoneme_wrapper, on_complete=_on_done)
        except Exception as e:
            logger.error(f"[RUNTIME] Audio speak error: {e}", exc_info=True)
            # If speak fails, still call on_complete and resume listening
            if on_complete:
                on_complete()
            if was_listening and self.state != AIRuntimeState.IDLE:
                schedule_once(lambda: self.enable_listening(), ECHO_TAIL_SECONDS)
    
    # ========================================================================
    # INTRO
    # ========================================================================
    
    def _run_intro_sequence(self):
        """Run intro."""
        if not self.ai:
            return
        
        if hasattr(self.ai, 'run_intro'):
            try:
                from .offline_ai_expression import OnboardingProfile
                profile = OnboardingProfile(
                    user_name=getattr(self.ai, 'user_name', 'User'),
                    ai_name=self.ai_name,
                    favorite_color=getattr(self.ai, 'favorite_color', 'blue'),
                    mode="extrovert" if self.mode == InteractionMode.EXTROVERT else "introvert",
                    wake_phrase="come on"
                )
                profile.birth_record = getattr(getattr(self.ai, "onboarding_profile", None),
                                               "birth_record", None)
                self.ai.run_intro(profile)
            except Exception as e:
                logger.error(f"[RUNTIME] Intro error: {e}")
                self._speak_text(f"Hello! I'm {self.ai_name}.")
        
        self._intro_complete = True
    
    # ========================================================================
    # CORPUS TRAINING
    # ========================================================================
    
    def start_corpus_training(self, corpus_path: str = "archive/Ubuntu-dialogue-corpus/",
                              num_dialogues: int = 500) -> bool:
        """Start corpus training."""
        if not HAS_CORPUS_TRAINER or not CorpusTrainer:
            logger.warning("[RUNTIME] Corpus trainer not available")
            return False

        if not self.corpus_trainer:
            self.corpus_trainer = CorpusTrainer(self.ai)

        logger.info(f"[RUNTIME] Starting training...")
        self._transition_to(AIRuntimeState.TRAINING)
        
        loaded = self.corpus_trainer.load_ubuntu_corpus(corpus_path, max_files=1)
        if loaded == 0:
            self._transition_to(AIRuntimeState.IDLE)
            return False
        
        def _train():
            stats = self.corpus_trainer.train_batch(num_dialogues=num_dialogues)
            logger.info(self.corpus_trainer.generate_training_report())
            schedule_once(lambda: self._transition_to(AIRuntimeState.IDLE), 0)
            schedule_once(lambda: self.ui.set_idle(), 0)
        
        import threading
        threading.Thread(target=_train, daemon=True).start()
        
        return True
    
    # ========================================================================
    # STATE MACHINE
    # ========================================================================
    
    def _transition_to(self, new_state: AIRuntimeState) -> bool:
        """State transition."""
        if not self._validate_transition(self.state, new_state):
            return False
        
        self.previous_state = self.state
        self.state = new_state
        self.last_state_change = time.time()
        
        logger.info(f"[RUNTIME] {self.previous_state.value} -> {self.state.value}")
        
        if new_state == AIRuntimeState.IDLE:
            self.ui.set_idle()
        elif new_state == AIRuntimeState.LISTENING:
            self.ui.set_listening()
        elif new_state == AIRuntimeState.THINKING:
            self.ui.set_thinking()
        elif new_state == AIRuntimeState.CONSOLIDATING:
            self.ui.set_consolidating()
        
        return True
    
    def _validate_transition(self, from_state: AIRuntimeState, to_state: AIRuntimeState) -> bool:
        """Validate transition."""
        if to_state in [AIRuntimeState.SHUTDOWN, AIRuntimeState.CONSOLIDATING, AIRuntimeState.TRAINING]:
            return True
        
        valid = {
            AIRuntimeState.BOOT: [AIRuntimeState.IDLE],
            AIRuntimeState.IDLE: [AIRuntimeState.LISTENING],
            AIRuntimeState.LISTENING: [AIRuntimeState.THINKING],
            AIRuntimeState.THINKING: [AIRuntimeState.SPEAKING],
            AIRuntimeState.SPEAKING: [AIRuntimeState.IDLE, AIRuntimeState.LISTENING],
            AIRuntimeState.CONSOLIDATING: [AIRuntimeState.IDLE],
            AIRuntimeState.TRAINING: [AIRuntimeState.IDLE],
            AIRuntimeState.SHUTDOWN: []
        }
        
        return to_state in valid.get(from_state, [])
    
    # ========================================================================
    # UTILITY
    # ========================================================================
    
    def _extract_ai_name(self, trigger: str) -> str:
        """The companion's name. Its born name wins: before, any summon took
        the words after a wake phrase as a new name ("hey I'm tired" renamed
        it "I'm tired", and "ko" matched inside "know")."""
        born = getattr(self.ai, 'ai_name', "") if self.ai else ""
        if born:
            return born
        words = trigger.split()
        lowered = [w.lower() for w in words]
        for phrase in self.wake_phrases:
            ptoks = phrase.lower().split()
            for i in range(len(lowered) - len(ptoks) + 1):
                if lowered[i:i + len(ptoks)] == ptoks and i + len(ptoks) < len(words):
                    return " ".join(words[i + len(ptoks):]).strip(" ,.!?").capitalize()
        return "KO"
    
    def _get_farewell(self) -> str:
        """Get farewell."""
        if self.mode == InteractionMode.EXTROVERT:
            return f"I'll be here! Say 'hey {self.ai_name}'."
        return f"Goodbye! Say 'come on {self.ai_name}' to talk."
    
    def get_status(self) -> dict:
        """Get status."""
        return {
            "state": self.state.value,
            "mode": self.mode.value,
            "ai_name": self.ai_name,
            "audio_ready": self.audio.is_ready,
            "listening": self.listening_enabled,
            "speaking": self.speech_in_progress,
            "vision_active": self.vision.is_active() if self.vision else False,
        }


def create_runtime(ai, screen, interaction_mode: str = "introvert",
                   language: str = "en-US", enable_vision: bool = True,
                   enable_corpus: bool = False, audio_engine=None) -> OfflineAIRuntime:
    """Create and boot Runtime."""
    mode = InteractionMode.EXTROVERT if interaction_mode.lower() == "extrovert" else InteractionMode.INTROVERT
    ui_adapter = AIRuntimeUIAdapter(screen)
    runtime = OfflineAIRuntime(ai, ui_adapter, mode, language, enable_vision,
                               enable_corpus, audio_engine=audio_engine)
    runtime.boot()
    ai.runtime = runtime
    return runtime
