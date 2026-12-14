/* Orthographic ray intersection against a filleted key, in logical pixels. */
#include "ward_surface.h"
#ifdef __wasm__
static unsigned char scratch[1024 * 768 * 4];
WNK_API unsigned char *buffer(void) {
    return scratch;
}
static float root(float x) {
    return __builtin_sqrtf(x);
}
#else
#include <math.h>
static float root(float x) {
    return sqrtf(x);
}
#endif
typedef struct {
    float x, y, z;
} P;
typedef struct {
    float w, h, r, half, fillet;
} Body;
typedef struct {
    float ycos, ysin, xcos, xsin;
} View;
static float low(float a, float b) {
    return a < b ? a : b;
}
static float high(float a, float b) {
    return a > b ? a : b;
}
static float clamp(float x) {
    return low(1, high(0, x));
}
static float absf(float x) {
    return x < 0 ? -x : x;
}
static float sqr(float x) {
    return x * x;
}
static float join(float u, float v) {
    if (u <= 0 || v <= 0)
        return high(u, v);
    return root(u * u + v * v);
}
static P local(View t, float x, float y, float z) {
    float m = t.xcos * z - t.xsin * y;
    return (P){t.ycos * x - t.ysin * m, t.xcos * y + t.xsin * z, t.ysin * x + t.ycos * m};
}
static float sdf(Body b, P p) {
    float u = absf(p.x) - b.w + b.r, v = absf(p.y) - b.h + b.r;
    return join(join(u, v) - b.r + b.fillet, absf(p.z) - b.half + b.fillet) - b.fillet;
}
static float trace(Body b, View view, float x, float y, P *hit) {
    float z = 12;
    for (int i = 0; i < 9; i++) {
        *hit = local(view, x, y, z);
        float distance = sdf(b, *hit);
        if (distance < .009f)
            return z;
        z -= distance;
        if (z < -10)
            break;
    }
    return -50;
}
static P normal(Body b, P p) {
    float q = sdf(b, p);
    float x = sdf(b, (P){p.x + .015f, p.y, p.z}) - q;
    float y = sdf(b, (P){p.x, p.y + .015f, p.z}) - q;
    float z = sdf(b, (P){p.x, p.y, p.z + .015f}) - q;
    float mag = 1 / root(x * x + y * y + z * z + .000000001f);
    return (P){x * mag, y * mag, z * mag};
}
static unsigned char byte(float x) {
    return (unsigned char)low(255, high(0, x + .5f));
}
static float sun(P n, float x, float y) {
    float h = clamp(n.x * (-.37f + x * .23f) + n.y * (-.53f + y * .3f) + n.z * .81f);
    return sqr(sqr(sqr(sqr(h))));
}
WNK_API int ward_surface(unsigned char *dst, int len, int w, int h, float scale, int kind, unsigned rgb,
                         float x, float y, float press, float reserved, float hover, unsigned flags) {
    if (!dst || w < 3 || h < 3 || w > 1024 || h > 768 || len < w * h * 4 || kind < 1 || kind > 4 ||
        !(scale >= 1 && scale <= 4 && x >= -1 && x <= 1 && y >= -1 && y <= 1 && press >= 0 && press <= 1 &&
          reserved == 1 && hover >= 0 && hover <= 1))
        return 0;
    float halfw = w / (2 * scale) - 4, halfh = h / (2 * scale) - 4;
    if (halfw < 4 || halfh < 4)
        return 0;
    int pill = kind == 1, mist = kind == 2, strip = kind == 3;
    int red = (flags & 1) ? 2 : 0;
    float yaw = .065f * x, pitch = -.066f * y;
    View view = {root(1 - yaw * yaw), yaw, root(1 - pitch * pitch), pitch};
    float rad = low(low(halfw, halfh), strip ? 13 : mist ? 7 : halfh);
    Body body = {halfw, halfh, rad, 1.95f, .84f};
    float base[3] = {(float)(rgb >> 16 & 255), (float)(rgb >> 8 & 255), (float)(rgb & 255)};
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++) {
            unsigned char *out = dst + 4 * (j * w + i);
            float u = ((i + .5f - w * .5f) / scale) * (1 + .026f * press);
            float v = ((j + .5f - h * .5f) / scale - .95f * press) * (1 + .033f * press);
            P hit;
            float z = trace(body, view, u, v, &hit);
            if (z < -20) {
                out[0] = out[1] = out[2] = out[3] = 0;
                continue;
            }
            unsigned hash = ((unsigned)i * 7747u ^ (unsigned)j * 977u) * 2654435761u;
            float grain = (float)(hash >> 26) * .03f - .96f;
            P n = normal(body, hit);
            float light = 12 * (-n.x * .45f - n.y * .74f) + sun(n, x, y) * 21;
            float tone = 1, gloss = 0, alpha = 1;
            if (pill) {
                tone = .995f - .016f * v / halfh - press * .058f;
                gloss = .26f * light + hover * 4.4f;
            } else if (strip) {
                float edge = 1 - n.z;
                tone = 1.015f - v * .0016f;
                gloss = light * .46f + 18 * edge + hover * 8 - press * 5;
            } else {
                alpha = clamp(.11f * hover + .15f * press);
                gloss = light;
            }
            float m = (flags & 2) ? alpha : 1;
            out[red] = byte((tone * base[0] + gloss + grain) * m);
            out[1] = byte((tone * base[1] + gloss + grain) * m);
            out[2 - red] = byte((tone * base[2] + gloss + grain) * m);
            out[3] = byte(255 * alpha);
        }
    return w * h * 4;
}

#include "ward_coast.inc"
