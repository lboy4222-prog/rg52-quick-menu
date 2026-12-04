"""SDL_ttf rasterization for the same Inter face used by the library theme."""
import ctypes as C
from functools import lru_cache

FACE = b"/roms/themes/es-theme-steam-inspired/_art/InterVariable.ttf"
RGBA32 = 0x16762004  # SDL_PIXELFORMAT_ABGR8888 on the little-endian R52


class Color(C.Structure):
    _fields_ = [("r", C.c_uint8), ("g", C.c_uint8), ("b", C.c_uint8), ("a", C.c_uint8)]


class Surface(C.Structure):
    _fields_ = [("flags", C.c_uint32), ("format", C.c_void_p), ("w", C.c_int),
                ("h", C.c_int), ("pitch", C.c_int), ("pixels", C.c_void_p)]


class Typeface:
    def __init__(self, path=FACE):
        self.ttf = C.CDLL("libSDL2_ttf-2.0.so.0")
        self.sdl = C.CDLL("libSDL2-2.0.so.0")
        self.path = path
        self.init = self.bind(self.ttf, "TTF_Init", C.c_int)
        self.open = self.bind(self.ttf, "TTF_OpenFont", C.c_void_p, C.c_char_p, C.c_int)
        self.render = self.bind(self.ttf, "TTF_RenderUTF8_Blended", C.c_void_p,
                                C.c_void_p, C.c_char_p, Color)
        self.convert = self.bind(self.sdl, "SDL_ConvertSurfaceFormat", C.POINTER(Surface),
                                 C.c_void_p, C.c_uint32, C.c_uint32)
        self.free = self.bind(self.sdl, "SDL_FreeSurface", None, C.c_void_p)
        if self.init() or not self.font(17):
            raise OSError("Inter unavailable")

    @staticmethod
    def bind(lib, name, result, *args):
        f = getattr(lib, name)
        f.argtypes, f.restype = args, result
        return f

    @lru_cache(maxsize=8)
    def font(self, size):
        return self.open(self.path, size)

    @lru_cache(maxsize=192)
    def ink(self, label, size):
        face = self.font(size)
        if not label or not face:
            return None
        raw = self.render(face, label.encode("utf-8"), Color(255, 255, 255, 255))
        if not raw:
            return None
        flat = self.convert(raw, RGBA32, 0)
        self.free(raw)
        if not flat:
            return None
        try:
            s = flat.contents
            data = C.string_at(s.pixels, s.h * s.pitch)
            rows = [data[y*s.pitch+3:y*s.pitch+s.w*4:4] for y in range(s.h)]
            nonempty = [y for y, line in enumerate(rows) if any(line)]
            return (s.w, rows[nonempty[0]:nonempty[-1]+1]) if nonempty else (s.w, [])
        finally:
            self.free(flat)

    def draw(self, pixels, panel_h, width, x, y, ink, color):
        w, rows = ink
        for dy, row in enumerate(rows):
            yy = y + dy
            if not 0 <= yy < panel_h:
                continue
            for dx in range(max(0, -x), min(w, width - x)):
                alpha = row[dx]
                if not alpha:
                    continue
                offset = ((x+dx)*panel_h + panel_h-1-yy)*4
                for i in range(3):
                    chan = (color >> (i*8)) & 255
                    pixels[offset+i] = (chan*alpha + pixels[offset+i]*(255-alpha)+127)//255
