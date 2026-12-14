#pragma once

#if defined(_WIN32)
#define WNK_API __declspec(dllexport)
#else
#define WNK_API __attribute__((visibility("default")))
#endif

/* Bounds include 4 logical pixels of clearance per side. Output is RGBA,
   flag 1 selects BGRA, flag 2 premultiplies alpha. Materials: 1 porcelain,
   2 text, 3 colored key, 4 icon. xy in [-1,1]; press and hover in [0,1].
   Keep the reserved argument at 1 to preserve the installed DLL ABI.
   Return bytes drawn, or 0 on bad input.
   The caller owns the output; this function retains no pointers. */
WNK_API int ward_surface(unsigned char *dst, int len, int w, int h, float scale,
                         int kind, unsigned rgb, float x, float y, float press,
                         float reserved, float hover, unsigned flags);

/* Full-bleed roster. state has count bytes: pending, ok, warning, fault,
   offline (0..4); active is a zero-based index or -1. Same pixel flags. */
WNK_API int ward_coast(unsigned char *dst, int capacity, int w, int h, const unsigned char *state,
                       int count, int active, unsigned rgb, float tilt, float pitch, float pressure,
                       unsigned flags);
