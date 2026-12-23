#!/usr/bin/env python3
"""
Offline AI Vision Capture - Android Camera Module
==================================================
Authors: Sunni (Sir) Morningstar & Cael Devo

Native Android Camera2 API integration for the Offline AI.
Provides:
- Camera preview and capture
- Face detection
- Image processing pipeline
- Integration with VisionManager

This module is owned by the Runtime and provides visual input
to the AI's vision system.
"""

import logging

from .agora_scheduling import schedule_once as _shared_schedule_once
import threading
import time
from typing import Callable, Optional, Dict, Any
from enum import Enum, auto
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Safe Kivy imports for Android startup
try:
    from kivy.clock import Clock
    from kivy.utils import platform
except ImportError:
    Clock = None
    platform = None

# ============================================================================
# PLATFORM DETECTION
# ============================================================================

IS_ANDROID = (platform == 'android') if platform else False

# Safe scheduling helper
def schedule_once(callback, delay=0):
    """Safely schedule a callback using Clock or threading fallback.

    Accepts both ``lambda: ...`` and Kivy-style ``lambda dt: ...``.
    """
    _shared_schedule_once(callback, delay)

if IS_ANDROID:
    try:
        from jnius import autoclass, PythonJavaClass, java_method, cast
        from android.runnable import run_on_ui_thread
        
        # Android Camera2 API
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        CameraManager = autoclass('android.hardware.camera2.CameraManager')
        CameraDevice = autoclass('android.hardware.camera2.CameraDevice')
        CameraCharacteristics = autoclass('android.hardware.camera2.CameraCharacteristics')
        CameraCaptureSession = autoclass('android.hardware.camera2.CameraCaptureSession')
        CaptureRequest = autoclass('android.hardware.camera2.CaptureRequest')
        ImageReader = autoclass('android.media.ImageReader')
        ImageFormat = autoclass('android.graphics.ImageFormat')
        Surface = autoclass('android.view.Surface')
        Size = autoclass('android.util.Size')
        
        # Face detection (may be unavailable on some devices/API levels)
        try:
            FaceDetector = autoclass('android.media.FaceDetector')
        except Exception as e:
            FaceDetector = None
            logger.warning(f"[VISION_CAPTURE] FaceDetector unavailable: {e}")
        

        # Camera frames are read on their own thread, never the UI thread.
        HandlerThread = autoclass('android.os.HandlerThread')
        Handler = autoclass('android.os.Handler')

        # Image processing
        ArrayList = autoclass('java.util.ArrayList')
        Bitmap = autoclass('android.graphics.Bitmap')
        BitmapConfig = autoclass('android.graphics.Bitmap$Config')
        BitmapFactory = autoclass('android.graphics.BitmapFactory')
        Matrix = autoclass('android.graphics.Matrix')
        
        JNIUS_AVAILABLE = True
        logger.info("[VISION_CAPTURE] Android Camera2 API available")
    except Exception as e:
        logger.exception(f"[VISION_CAPTURE] Android Camera2/JNI init failed: {e}")
        JNIUS_AVAILABLE = False
else:
    JNIUS_AVAILABLE = False


# ============================================================================
# ENUMERATIONS
# ============================================================================

class CameraState(Enum):
    """Camera operational states"""
    UNINITIALIZED = auto()
    INITIALIZING = auto()
    READY = auto()
    PREVIEW = auto()
    CAPTURING = auto()
    ERROR = auto()


# CameraDevice.StateCallback error codes, as Android names them.
CAMERA_ERRORS = {1: "the camera is in use by another app", 2: "too many cameras are open",
                 3: "the camera is turned off by the device's policy",
                 4: "the camera device failed", 5: "the camera service failed"}
REOPEN_DELAYS = (2.0, 5.0, 15.0)   # seconds before each try to reopen a lost camera


class DetectionType(Enum):
    """Types of visual detection available"""
    FACE = "face"
    MOTION = "motion"
    OBJECT = "object"


# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class FaceDetection:
    """Detected face data"""
    x: float  # Normalized 0-1
    y: float
    width: float
    height: float
    confidence: float
    has_smile: bool = False
    left_eye_open: bool = True
    right_eye_open: bool = True


@dataclass
class VisionFrame:
    """Processed vision frame"""
    timestamp: float
    width: int
    height: int
    faces: list
    motion_detected: bool
    dominant_color: tuple
    brightness: float
    # Real samples taken from the camera image (None when unavailable).
    luma: Optional[list] = None          # brightness 0..255, row by row
    grid_width: int = 0
    grid_height: int = 0
    chroma_u: Optional[list] = None      # colour samples 0..255
    chroma_v: Optional[list] = None
    chroma_width: int = 0
    chroma_height: int = 0
    face_count: int = 0                  # faces found by the phone's detector


# ============================================================================
# SAMPLING (pure, testable)
# ============================================================================

# Scene grid: enough for brightness, movement and colour, cheap to read.
SCENE_COLS, SCENE_ROWS = 16, 12
CHROMA_COLS, CHROMA_ROWS = 8, 6
# Face grid, upright (portrait). Width must be even for the detector.
FACE_COLS, FACE_ROWS = 60, 80
SNAP_LONG, SNAP_SHORT = 160, 120  # snapshot size for asking about a thing
SCENE_INTERVAL = 0.5    # seconds between scene readings
FACE_INTERVAL = 1.5     # seconds between face checks


def sample_plane(get, row_stride: int, pixel_stride: int, width: int, height: int,
                 cols: int, rows: int, rotate: int = 0) -> list:
    """Sample a cols x rows grid (unsigned 0..255) from one image plane.

    get(index) returns the byte at index (signed or unsigned). rotate is
    the clockwise rotation (0, 90, 180, 270) that makes the image upright;
    the grid is laid out in the rotated (upright) orientation.
    """
    out = []
    for oy in range(rows):
        fy = (oy + 0.5) / rows
        for ox in range(cols):
            fx = (ox + 0.5) / cols
            if rotate == 90:
                sx, sy = fy, 1.0 - fx
            elif rotate == 180:
                sx, sy = 1.0 - fx, 1.0 - fy
            elif rotate == 270:
                sx, sy = 1.0 - fy, fx
            else:
                sx, sy = fx, fy
            x = min(width - 1, int(sx * width))
            y = min(height - 1, int(sy * height))
            out.append(int(get(y * row_stride + x * pixel_stride)) & 0xFF)
    return out


def upsample2(grid: list, cols: int, rows: int) -> list:
    """Double a cols x rows grid in both directions (nearest neighbour)."""
    out = []
    for y in range(rows * 2):
        row = grid[(y // 2) * cols:(y // 2 + 1) * cols]
        for value in row:
            out.append(value)
            out.append(value)
    return out


def gray_argb(luma: list) -> list:
    """Grey ARGB pixels as signed Java ints, for Bitmap.createBitmap."""
    pixels = []
    for y in luma:
        value = 0xFF000000 | (y << 16) | (y << 8) | y
        pixels.append(value - 0x100000000 if value >= 0x80000000 else value)
    return pixels


# ============================================================================
# ANDROID CAMERA IMPLEMENTATION
# ============================================================================

class AndroidCameraCapture:
    """
    Android Camera2 implementation.
    
    Handles camera lifecycle, preview, and capture.
    Works with the Runtime for coordinated access.
    """

    # Defaults for the reopen bookkeeping, so a capture made without __init__
    # (tests build one bare) still reads them.
    wanted = False
    reopen_tries = 0
    reached = "not started"
    last_problem = ""
    
    def __init__(self, facing: str = "front"):
        """
        Args:
            facing: "front" or "back" camera
        """
        self.facing = facing
        self.state = CameraState.UNINITIALIZED
        
        # Android objects
        self._camera_manager = None
        self._camera_id = None
        self._camera_device = None
        self._image_reader = None
        self._capture_session = None
        self._surface = None
        
        # Callbacks
        self.on_frame: Optional[Callable[[VisionFrame], None]] = None
        self.on_face_detected: Optional[Callable[[list], None]] = None
        
        # Frame processing
        self._last_frame_time = 0
        self._frame_interval = SCENE_INTERVAL
        self._frame_count = 0
        self._last_face_time = 0.0
        self._last_face_count = 0
        self._face_rotation = 270   # front cameras usually; flips if none found
        self._face_detector = None
        self._snapshot_cb = None   # set by request_snapshot

        # What went wrong last, and how far the camera got (Sir's Dec 16 log showed
        # ERROR with no frames and nothing to say why); exported with the log.
        self.last_problem = ""
        self.reached = "not started"
        self.reopen_tries = 0
        self.wanted = False            # started and not stopped: a lost camera is reopened

        # Java callbacks must stay referenced or they are garbage collected.
        self._java_refs = {}
        self._thread = None
        self._handler = None
        
        # Thread safety
        self._lock = threading.Lock()
        
        if IS_ANDROID and JNIUS_AVAILABLE:
            self._initialize()
        else:
            self.state = CameraState.ERROR
            self.last_problem = "not on Android, or the Java bridge is missing"
            logger.error("[CAMERA] Not available - not on Android or JNIUS missing")
    
    def _initialize(self):
        """Initialize camera manager and find camera"""
        try:
            self.state = CameraState.INITIALIZING
            
            activity = PythonActivity.mActivity
            self._camera_manager = activity.getSystemService('camera')
            
            # Find camera
            camera_ids = self._camera_manager.getCameraIdList()
            
            for cid in camera_ids:
                characteristics = self._camera_manager.getCameraCharacteristics(cid)
                facing_lens = characteristics.get(CameraCharacteristics.LENS_FACING)
                
                # LENS_FACING_FRONT = 0, LENS_FACING_BACK = 1
                if self.facing == "front" and facing_lens == 0:
                    self._camera_id = cid
                    break
                elif self.facing == "back" and facing_lens == 1:
                    self._camera_id = cid
                    break
            
            if not self._camera_id:
                # Fallback to first available
                self._camera_id = camera_ids[0] if len(camera_ids) > 0 else None
            
            if self._camera_id:
                logger.info(f"[CAMERA] Found camera: {self._camera_id}")
                self.state = CameraState.READY
            else:
                logger.error("[CAMERA] No camera found")
                self.last_problem = "the phone listed no camera"
                self.state = CameraState.ERROR
                
        except Exception as e:
            logger.error(f"[CAMERA] Init error: {e}")
            self.last_problem = f"looking for the camera failed: {e}"
            self.state = CameraState.ERROR
    
    def start_preview(self, surface=None):
        """
        Start camera preview.
        
        Args:
            surface: Optional Surface to render preview to
        """
        if self.state == CameraState.ERROR and self._camera_manager is None and IS_ANDROID \
                and JNIUS_AVAILABLE:
            self._initialize()          # looking for the camera failed before: look again
        if self.state == CameraState.ERROR and self._camera_id is not None:
            self.state = CameraState.READY   # a lost camera is opened again from the start
        if self.state not in [CameraState.READY, CameraState.PREVIEW]:
            logger.error(f"[CAMERA] Cannot start preview from state {self.state}")
            return False
        self.wanted = True
        
        try:
            # Frames are read on a thread of their own.
            if self._thread is None:
                self._thread = HandlerThread("AgoraCamera")
                self._thread.start()
                self._handler = Handler(self._thread.getLooper())

            # Create image reader for frame capture
            self._image_reader = ImageReader.newInstance(
                640, 480,  # Resolution
                ImageFormat.YUV_420_888,
                2  # Max images
            )
            
            # Set up image available listener
            self._setup_image_listener()
            
            # Open camera
            handler = None  # Use main thread handler
            
            class StateCallback(PythonJavaClass):
                __javainterfaces__ = ['android/hardware/camera2/CameraDevice$StateCallback']
                __javacontext__ = 'app'
                
                def __init__(self, capture):
                    super().__init__()
                    self.capture = capture
                
                @java_method('(Landroid/hardware/camera2/CameraDevice;)V')
                def onOpened(self, camera):
                    self.capture._on_camera_opened(camera)
                
                @java_method('(Landroid/hardware/camera2/CameraDevice;)V')
                def onDisconnected(self, camera):
                    self.capture._on_camera_disconnected(camera)
                
                @java_method('(Landroid/hardware/camera2/CameraDevice;I)V')
                def onError(self, camera, error):
                    self.capture._on_camera_error(camera, error)
            
            callback = StateCallback(self)
            self._java_refs["state"] = callback
            
            def _open_logged():
                try:
                    self._camera_manager.openCamera(self._camera_id, callback, handler)
                    self.reached = "asked to open"
                except Exception as e:
                    # Thrown on the UI thread, where nothing else would see it.
                    self._lost(f"opening the camera failed: {e}")
            # PREVIEW before the open is posted, so a failure there is not overwritten.
            self.state = CameraState.PREVIEW
            run_on_ui_thread(_open_logged)()
            logger.info("[CAMERA] Preview starting...")
            return True
            
        except Exception as e:
            logger.error(f"[CAMERA] Start preview error: {e}")
            self.last_problem = f"starting the camera failed: {e}"
            self.state = CameraState.ERROR
            return False
    
    def _setup_image_listener(self):
        """Set up image available listener"""
        camera = self
        
        class ImageListener(PythonJavaClass):
            __javainterfaces__ = ['android/media/ImageReader$OnImageAvailableListener']
            __javacontext__ = 'app'
            
            def __init__(self):
                super().__init__()
            
            @java_method('(Landroid/media/ImageReader;)V')
            def onImageAvailable(self, reader):
                camera._process_image(reader)
        
        listener = ImageListener()
        self._java_refs["image"] = listener
        # A null handler needs a Looper on this thread, which Python's
        # thread does not have; the camera thread has one.
        self._image_reader.setOnImageAvailableListener(listener, self._handler)
    
    def _on_camera_opened(self, camera):
        """Called when camera is opened"""
        logger.info("[CAMERA] Device opened")
        self._camera_device = camera
        self.reached = "opened"
        
        # Create capture session. The method takes a java.util.List, so the surface
        # goes in an ArrayList, not a Python list (which the bridge turns into an array).
        surfaces = ArrayList()
        surfaces.add(self._image_reader.getSurface())
        
        class SessionCallback(PythonJavaClass):
            __javainterfaces__ = ['android/hardware/camera2/CameraCaptureSession$StateCallback']
            __javacontext__ = 'app'
            
            def __init__(self, capture):
                super().__init__()
                self.capture = capture
            
            @java_method('(Landroid/hardware/camera2/CameraCaptureSession;)V')
            def onConfigured(self, session):
                self.capture._on_session_configured(session)
            
            @java_method('(Landroid/hardware/camera2/CameraCaptureSession;)V')
            def onConfigureFailed(self, session):
                logger.error("[CAMERA] Session configuration failed")
                self.capture._lost("the camera would not set up its picture stream")
        
        callback = SessionCallback(self)
        self._java_refs["session"] = callback
        
        @run_on_ui_thread
        def _create_session():
            try:
                self._camera_device.createCaptureSession(surfaces, callback, None)
                self.reached = "setting up the picture stream"
            except Exception as e:
                self._lost(f"setting up the picture stream failed: {e}")
        
        _create_session()
    
    def _on_session_configured(self, session):
        """Called when capture session is ready"""
        logger.info("[CAMERA] Capture session ready")
        self._capture_session = session
        self.reached = "picture stream ready"
        
        # Build capture request
        request_builder = self._camera_device.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW)
        request_builder.addTarget(self._image_reader.getSurface())
        
        # Set auto-focus
        request_builder.set(CaptureRequest.CONTROL_AF_MODE, 
                          CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
        
        # Start repeating capture
        @run_on_ui_thread
        def _start_capture():
            try:
                self._capture_session.setRepeatingRequest(
                    request_builder.build(),
                    None,  # No capture callback for now
                    None
                )
                logger.info("[CAMERA] Preview active")
                self.reached = "sending pictures"
            except Exception as e:
                logger.error(f"[CAMERA] Capture error: {e}")
                self._lost(f"starting the picture stream failed: {e}")
        
        _start_capture()
    
    def _on_camera_disconnected(self, camera):
        """Handle camera disconnection.

        Android disconnects the camera when another app takes it or this app
        goes to the background. Its documentation asks the app to close the
        device here; a device left open keeps sending callbacks into an app
        that can no longer use them.
        """
        logger.warning("[CAMERA] Disconnected")
        self.last_problem = "Android took the camera away (another app, or the app was hidden)"
        self._release_after_loss(camera)

    def _on_camera_error(self, camera, error):
        """Handle camera error (closed as for a disconnection)."""
        logger.error(f"[CAMERA] Error: {error}")
        try:
            code = int(error)
        except Exception:
            code = -1
        self.last_problem = f"camera error {code}: {CAMERA_ERRORS.get(code, 'unknown')}"
        self._release_after_loss(camera)

    def _release_after_loss(self, camera):
        try:
            if camera is not None:
                camera.close()
        except Exception as e:
            logger.debug(f"[CAMERA] Close after loss: {e}")
        self._capture_session = None
        self._camera_device = None
        self.state = CameraState.ERROR
        self._schedule_reopen()

    def _lost(self, problem: str):
        """A step failed: say which, and try again later."""
        logger.error(f"[CAMERA] {problem}")
        self.last_problem = problem
        device, self._camera_device = self._camera_device, None
        try:
            if device is not None:
                device.close()
        except Exception:
            pass
        self._capture_session = None
        self.state = CameraState.ERROR
        self._schedule_reopen()

    def _schedule_reopen(self):
        """Open a lost camera again, a few times, further apart each time. Common
        Camera2 practice: close on loss, reopen once the other user lets go."""
        if not self.wanted or self.reopen_tries >= len(REOPEN_DELAYS):
            return
        delay = REOPEN_DELAYS[self.reopen_tries]
        self.reopen_tries += 1

        def _again(*_):
            if not self.wanted or self.state != CameraState.ERROR:
                return
            self._close_reader()
            logger.info(f"[CAMERA] Reopening (try {self.reopen_tries})")
            self.start_preview()
        schedule_once(_again, delay)

    def _close_reader(self):
        if self._image_reader is not None:
            try:
                self._image_reader.close()
            except Exception:
                pass
            self._image_reader = None
    
    def _process_image(self, reader):
        """Read a frame: real brightness/colour samples and a face count.

        Every image is acquired and closed, even when skipped, so the
        reader never fills up and stops sending frames.
        """
        try:
            image = reader.acquireLatestImage()
        except Exception as e:
            logger.debug(f"[CAMERA] Acquire error: {e}")
            return
        if not image:
            return

        now = time.time()
        if self.reopen_tries:
            self.reopen_tries = 0       # pictures are coming: a later loss gets fresh tries
        self.reached = "sending pictures"
        try:
            if self._snapshot_cb is not None:
                callback, self._snapshot_cb = self._snapshot_cb, None
                self._take_snapshot(image, callback, now)
            if now - self._last_frame_time < self._frame_interval:
                return  # Throttle
            self._last_frame_time = now
            self._frame_count += 1

            width = image.getWidth()
            height = image.getHeight()
            planes = image.getPlanes()

            y_plane = planes[0]
            y_buf = y_plane.getBuffer()
            y_stride, y_pix = y_plane.getRowStride(), y_plane.getPixelStride()
            luma = sample_plane(y_buf.get, y_stride, y_pix, width, height,
                                SCENE_COLS, SCENE_ROWS)

            u = v = None
            if len(planes) >= 3:
                u_plane, v_plane = planes[1], planes[2]
                cw, ch = max(1, width // 2), max(1, height // 2)
                u = sample_plane(u_plane.getBuffer().get, u_plane.getRowStride(),
                                 u_plane.getPixelStride(), cw, ch, CHROMA_COLS, CHROMA_ROWS)
                v = sample_plane(v_plane.getBuffer().get, v_plane.getRowStride(),
                                 v_plane.getPixelStride(), cw, ch, CHROMA_COLS, CHROMA_ROWS)

            face_count = self._last_face_count
            if FaceDetector is not None and now - self._last_face_time >= FACE_INTERVAL:
                self._last_face_time = now
                face_count = self._count_faces(y_buf.get, y_stride, y_pix, width, height)
                self._last_face_count = face_count

            frame = VisionFrame(
                timestamp=now,
                width=width,
                height=height,
                faces=[],  # positions are not read; see face_count
                motion_detected=False,
                dominant_color=(0.5, 0.5, 0.5),
                brightness=sum(luma) / (255.0 * len(luma)),
                luma=luma, grid_width=SCENE_COLS, grid_height=SCENE_ROWS,
                chroma_u=u, chroma_v=v,
                chroma_width=CHROMA_COLS if u else 0,
                chroma_height=CHROMA_ROWS if u else 0,
                face_count=face_count,
            )

            if self.on_frame:
                schedule_once(lambda: self.on_frame(frame), 0)
        except Exception as e:
            logger.error(f"[CAMERA] Image processing error: {e}")
        finally:
            try:
                image.close()
            except Exception:
                pass

    def request_snapshot(self, callback) -> bool:
        """Ask for a small upright colour picture of the next frame.

        callback(snapshot) runs on the main thread with an
        engine.agora_naming.Snapshot, or None if it could not be taken.
        """
        if self.state != CameraState.PREVIEW:
            return False
        self._snapshot_cb = callback
        return True

    def _take_snapshot(self, image, callback, now):
        """Small upright RGB copy of this frame (kept in memory only)."""
        from .agora_naming import Snapshot, yuv_planes_to_rgb
        snapshot = None
        try:
            width, height = image.getWidth(), image.getHeight()
            planes = image.getPlanes()
            rotate = self._face_rotation
            cols, rows = ((SNAP_SHORT, SNAP_LONG) if rotate in (90, 270)
                          else (SNAP_LONG, SNAP_SHORT))
            yp = planes[0]
            luma = sample_plane(yp.getBuffer().get, yp.getRowStride(), yp.getPixelStride(),
                                width, height, cols, rows, rotate=rotate)
            if len(planes) >= 3:
                cw, ch = max(1, width // 2), max(1, height // 2)
                up, vp = planes[1], planes[2]
                # Colour is sampled at half size and spread out, as the
                # camera stores it.
                hc, hr = cols // 2, rows // 2
                u = upsample2(sample_plane(up.getBuffer().get, up.getRowStride(),
                                           up.getPixelStride(), cw, ch, hc, hr,
                                           rotate=rotate), hc, hr)
                v = upsample2(sample_plane(vp.getBuffer().get, vp.getRowStride(),
                                           vp.getPixelStride(), cw, ch, hc, hr,
                                           rotate=rotate), hc, hr)
            else:
                u = v = [128] * len(luma)
            snapshot = Snapshot(rgb=yuv_planes_to_rgb(luma, u, v, cols, rows),
                                width=cols, height=rows, taken_at=now)
        except Exception as e:
            logger.warning(f"[CAMERA] Snapshot failed: {e}")
        schedule_once(lambda: callback(snapshot), 0)

    def _count_faces(self, get, row_stride, pixel_stride, width, height) -> int:
        """Count faces with the phone's own detector on a small upright copy.

        The sensor image is sideways; which way depends on the phone, so
        when no face is found the other rotation is tried next time.
        """
        try:
            luma = sample_plane(get, row_stride, pixel_stride, width, height,
                                FACE_COLS, FACE_ROWS, rotate=self._face_rotation)
            bitmap = Bitmap.createBitmap(gray_argb(luma), FACE_COLS, FACE_ROWS,
                                         BitmapConfig.RGB_565)
            if self._face_detector is None:
                self._face_detector = FaceDetector(FACE_COLS, FACE_ROWS, 2)
            found = int(self._face_detector.findFaces(bitmap, [None, None]) or 0)
            bitmap.recycle()
            if found == 0:
                self._face_rotation = 90 if self._face_rotation == 270 else 270
            return found
        except Exception as e:
            logger.debug(f"[CAMERA] Face check error: {e}")
            return 0
    
    def stop_preview(self):
        """Stop camera preview"""
        try:
            if self._capture_session:
                @run_on_ui_thread
                def _stop():
                    self._capture_session.stopRepeating()
                    self._capture_session.close()
                _stop()
                self._capture_session = None
            
            if self._camera_device:
                @run_on_ui_thread
                def _close():
                    self._camera_device.close()
                _close()
                self._camera_device = None
            
            if self._image_reader:
                self._image_reader.close()
                self._image_reader = None

            if self._thread is not None:
                try:
                    self._thread.quitSafely()
                except Exception:
                    pass
                self._thread = None
                self._handler = None
            
            self.state = CameraState.READY
            self.wanted = False
            self.reopen_tries = 0
            logger.info("[CAMERA] Preview stopped")
            
        except Exception as e:
            logger.error(f"[CAMERA] Stop error: {e}")
    
    def capture_photo(self) -> Optional[bytes]:
        """
        Capture a single photo.
        Returns JPEG bytes or None.
        """
        # TODO: Implement still capture
        logger.info("[CAMERA] Photo capture not yet implemented")
        return None
    
    def get_status(self) -> Dict[str, Any]:
        """Get camera status"""
        return {
            "state": self.state.name,
            "facing": self.facing,
            "camera_id": self._camera_id,
            "frame_count": self._frame_count,
            "reached": self.reached,
            "problem": self.last_problem,
            "reopen_tries": self.reopen_tries,
            "fps": 1.0 / self._frame_interval if self._frame_interval > 0 else 0
        }


# ============================================================================
# VISION PROCESSOR
# ============================================================================

class VisionProcessor:
    """
    Processes vision frames and extracts meaningful information.
    Integrates with the AI's VisionManager.
    """
    
    def __init__(self, vision_manager=None):
        self.vision_manager = vision_manager
        self.frame_history = []
        self.max_history = 30
        
        # Detection settings
        self.detect_faces = True
        self.detect_motion = True
        self.detect_brightness = True
        
        # Callbacks
        self.on_person_present: Optional[Callable[[bool], None]] = None
        self.on_attention_change: Optional[Callable[[bool], None]] = None
        
        # State tracking
        self._person_present = False
        self._attention_detected = False
    
    def process_frame(self, frame: VisionFrame):
        """Process a vision frame"""
        # Add to history
        self.frame_history.append(frame)
        if len(self.frame_history) > self.max_history:
            self.frame_history.pop(0)
        
        # Detect person presence
        faces = max(len(frame.faces), getattr(frame, "face_count", 0) or 0)
        person_now = faces > 0 or self._detect_person_heuristic(frame)
        if person_now != self._person_present:
            self._person_present = person_now
            if self.on_person_present:
                self.on_person_present(person_now)
        
        # Update vision manager if available
        if self.vision_manager:
            self._update_vision_manager(frame)
        
        # Log occasionally
        if len(self.frame_history) % 30 == 0:
            logger.debug(f"[VISION] Frame: {frame.width}x{frame.height}, "
                        f"faces={len(frame.faces)}, brightness={frame.brightness:.2f}")
    
    def _detect_person_heuristic(self, frame: VisionFrame) -> bool:
        """Heuristic detection of person presence without ML"""
        # Simple heuristic: motion + bright area
        if len(self.frame_history) < 2:
            return False
        
        prev = self.frame_history[-2]
        brightness_change = abs(frame.brightness - prev.brightness)
        
        # Significant brightness change might indicate presence
        return brightness_change > 0.2
    
    def _update_vision_manager(self, frame: VisionFrame):
        """Update the AI's vision manager with frame data"""
        try:
            # Create visual analysis dict
            analysis = {
                "faces_detected": len(frame.faces),
                "brightness": frame.brightness,
                "motion": frame.motion_detected,
                "timestamp": frame.timestamp
            }
            
            # Add face details
            if frame.faces:
                analysis["primary_face"] = {
                    "x": frame.faces[0].x,
                    "y": frame.faces[0].y,
                    "confidence": frame.faces[0].confidence
                }
            
            # Store in vision manager if it has the method
            if hasattr(self.vision_manager, 'add_frame_analysis'):
                self.vision_manager.add_frame_analysis(analysis)
                
        except Exception as e:
            logger.error(f"[VISION] Update error: {e}")
    
    def get_summary(self) -> Dict[str, Any]:
        """Get summary of recent vision data"""
        if not self.frame_history:
            return {"status": "no_data"}
        
        recent = self.frame_history[-30:]
        
        return {
            "frames_processed": len(self.frame_history),
            "avg_brightness": sum(f.brightness for f in recent) / len(recent),
            "faces_detected": sum(len(f.faces) for f in recent),
            "person_present": self._person_present,
            "attention_detected": self._attention_detected
        }


# ============================================================================
# UNIFIED VISION CAPTURE (Owned by Runtime)
# ============================================================================

class VisionCapture:
    """
    Unified vision capture system.
    
    Combines camera capture and vision processing.
    Owned by Runtime, provides visual input to AI.
    """
    
    def __init__(self, facing: str = "front", vision_manager=None):
        self.camera = AndroidCameraCapture(facing)
        self.processor = VisionProcessor(vision_manager)
        
        # Runtime callbacks
        self.on_person_present = None
        self.on_face_detected = None
        self.on_frame = None
        
        # Camera frames go to the processor and then on to the runtime.
        self.camera.on_frame = self._on_camera_frame
        self.processor.on_person_present = self._on_person_change
        
        self._active = False
        
        logger.info(f"[VISION_CAPTURE] Initialized (facing={facing})")
    
    def _on_camera_frame(self, frame: VisionFrame):
        """Process a frame and pass it on to the runtime."""
        self.processor.process_frame(frame)
        if self.on_frame:
            self.on_frame(frame)

    def request_snapshot(self, callback) -> bool:
        """Ask the camera for a small colour picture of what it sees now."""
        camera = getattr(self, "camera", None)
        if camera is None or not hasattr(camera, "request_snapshot"):
            return False
        return bool(camera.request_snapshot(callback))

    def _on_person_change(self, present: bool):
        """Forward person detection to runtime"""
        if self.on_person_present:
            self.on_person_present(present)
    
    def start(self) -> bool:
        """Start vision capture"""
        if self._active and self.camera.state == CameraState.PREVIEW:
            return True
        if self._active:
            # The camera was lost (disconnected, or released on pause):
            # close what is left of it and open it again.
            self.camera.stop_preview()
            self._active = False

        success = self.camera.start_preview()
        if success:
            self._active = True
            logger.info("[VISION_CAPTURE] Started")
        
        return success
    
    def stop(self):
        """Stop vision capture"""
        if not self._active:
            return
        
        self.camera.stop_preview()
        self._active = False
        logger.info("[VISION_CAPTURE] Stopped")
    
    def is_active(self) -> bool:
        """Check if vision capture is active"""
        return self._active and self.camera.state == CameraState.PREVIEW
    
    def get_summary(self) -> Dict[str, Any]:
        """Get vision summary for AI consumption"""
        return {
            "camera": self.camera.get_status(),
            "processing": self.processor.get_summary()
        }


# ============================================================================
# MOCK IMPLEMENTATION
# ============================================================================

class MockVisionCapture:
    """Mock vision capture for desktop testing"""
    
    def __init__(self, facing: str = "front", vision_manager=None):
        self.facing = facing
        self._active = False
        self.on_person_present = None
        self.on_face_detected = None
        self.on_frame = None
        logger.info("[VISION_CAPTURE] Using MOCK (desktop mode)")
    
    def start(self) -> bool:
        self._active = True
        logger.info("[VISION_CAPTURE] MOCK: Started")
        return True
    
    def stop(self):
        self._active = False
        logger.info("[VISION_CAPTURE] MOCK: Stopped")
    
    def is_active(self) -> bool:
        return self._active

    def request_snapshot(self, callback) -> bool:
        return False
    
    def get_summary(self) -> Dict[str, Any]:
        return {
            "camera": {"state": "MOCK"},
            "processing": {"status": "mock_data"}
        }


# ============================================================================
# FACTORY
# ============================================================================

def create_vision_capture(facing: str = "front", vision_manager=None):
    """
    Create appropriate vision capture for platform.
    
    On Android: Native Android Camera2
    On Desktop: Mock
    """
    if IS_ANDROID and JNIUS_AVAILABLE:
        return VisionCapture(facing, vision_manager)
    else:
        return MockVisionCapture(facing, vision_manager)
