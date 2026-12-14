/* A coastline, not a topology diagram: x follows roster order, and each
   light represents one actual result. Geometry is independent of names. */
static float ripple(float phase) {
    /* phase measured in turns; avoid a platform-specific math import in WebAssembly. */
    float t = phase - (int)phase;
    if (t < -.5f)
        t += 1;
    if (t > .5f)
        t -= 1;
    float u = 8 * t * (1 - 2 * absf(t));
    return u * (.775f + .225f * absf(u));
}
static float crest(float u, float d, float tilt, float pitch) {
    float x = u + (d - .5f) * .044f * tilt;
    float bank = ripple(.87f * x + .07f + .20f * d);
    float current = ripple(1.62f * x + .037f - d * .22f);
    float bend = ripple(2.72f * x + .31f + d * .13f);
    return .595f + .48f * (d - .5f) + .135f * bank + .109f * current + .038f * bend + (d - .5f) * pitch * .09f +
           .02f * tilt * current;
}
/* Back-to-front premultiplied source-over. */
static void mark(unsigned char *pixel, float opacity, float r, float g, float b) {
    float alpha = clamp(opacity), inv = 1 - alpha;
    pixel[0] = byte(pixel[0] * inv + r * alpha);
    pixel[1] = byte(pixel[1] * inv + g * alpha);
    pixel[2] = byte(pixel[2] * inv + b * alpha);
    pixel[3] = byte(pixel[3] * inv + 255 * alpha);
}
static void strand(unsigned char *dst, int w, int h, int x, float y, float strength, float r, float g,
                   float b) {
    int k = (int)y;
    if (k < 0 || k + 1 >= h)
        return;
    float f = y - k;
    mark(dst + 4 * (k * w + x), strength * (1 - f), r, g, b);
    mark(dst + 4 * ((k + 1) * w + x), strength * f, r, g, b);
}
WNK_API int ward_coast(unsigned char *dst, int capacity, int w, int h, const unsigned char *state, int count,
                       int active, unsigned rgb, float tilt, float pitch, float pressure, unsigned flags) {
    if (!dst || w < 40 || h < 20 || w > 1024 || h > 768 || capacity < 4 * w * h || count < 0 || count > 64 ||
        (count && !state) || active < -1 || active >= count ||
        !(tilt >= -1 && tilt <= 1 && pitch >= -1 && pitch <= 1 && pressure >= 0 && pressure <= 1))
        return 0;
    int bytes = 4 * w * h;
    for (int i = 0; i < bytes; i++)
        dst[i] = 0;
    float scale = w / 356.f;
    float r = (float)(rgb >> 16 & 255), g = (float)(rgb >> 8 & 255), b = (float)(rgb & 255);
    for (int x = 0; x < w; x++) {
        float u = (x + .5f) / w;
        float edge = clamp((.5f - absf(u - .5f)) * 7.1f);
        float coast = crest(u, .50f, tilt, pitch);
        float focus = active < 0 ? 0 : clamp(1 - absf((active + .5f) / count - u) * 4.9f);
        float glow = coast * h;
        for (int y = 0; y < h; y++) {
            float dy = y / (float)h - coast;
            float haze = (.13f + .066f * focus) * sqr(clamp(1 - absf(dy) * 2.15f)) * edge;
            if (haze > .001f)
                mark(dst + 4 * (y * w + x), haze, r, g, b);
        }
        for (int layer = 0; layer < 48; layer++) {
            float d = layer / 47.f;
            float elevation = crest(u, d, tilt, pitch);
            float fold = sqr(ripple(.84f * u - .17f * d - .09f));
            float attenuation = sqr(1 - absf(d - .45f) * 1.74f);
            float v = (.095f + .24f * fold + .20f * focus) * attenuation * edge;
            float shimmer = 1 + .18f * ripple(.74f * u + .15f * d - .19f * tilt);
            strand(dst, w, h, x, h * elevation, v * scale, r * shimmer, g * shimmer, b * shimmer);
        }
        strand(dst, w, h, x, glow, .65f * edge * scale, r + 37, g + 18, b + 19);
    }
    for (int i = 0; i < count; i++) {
        float u = (i + .5f) / count;
        int picked = i == active, fault = state[i] == 3, dim = state[i] == 0 || state[i] == 4;
        float baseY = crest(u, .50f, tilt, pitch) * h;
        float height = (picked ? 21.f : 12.f) * (picked ? (1 - .33f * pressure) : 1.f);
        float peak = baseY - height * scale, center = w * u + tilt * scale * (picked ? 2.3f : .8f);
        float R = fault ? 252 : state[i] == 2 ? 245 : r;
        float G = fault ? 139 : state[i] == 2 ? 195 : g;
        float B = fault ? 106 : state[i] == 2 ? 122 : b;
        if (dim) {
            R = 159;
            G = 162;
            B = 158;
        }
        float rad = (picked ? 4.8f : 3.15f) * scale * low(1.f, 9.f / count);
        int left = (int)high(0, center - 23 * scale), right = (int)low((float)w, center + 23 * scale + 1);
        int top = (int)high(0, peak - 23 * scale), bottom = (int)low((float)h, baseY + 7 * scale + 1);
        for (int y = top; y < bottom; y++)
            for (int x = left; x < right; x++) {
                unsigned char *v = dst + 4 * (w * y + x);
                float dx = (x + .5f - center) / scale, dy = (y + .5f - peak) / scale;
                float dist = root(dx * dx + dy * dy);
                float fog = sqr(clamp(1 - dist / (picked ? 22 : 13)));
                mark(v, fog * (dim ? .04f : picked ? .35f : .24f), R, G, B);
                if (dy >= 0 && y < baseY)
                    mark(v, clamp(1 - absf(dx)) * (dim ? .28f : .86f), R, G, B);
                float ring = absf(root(dx * dx + 5 * sqr((y - baseY) / scale)) - (picked ? 8.4f : 5.f));
                if (ring < 1.1f)
                    mark(v, clamp(1.1f - ring) * .75f, R, G, B);
                if (picked)
                    mark(v, clamp(1 - absf(dist - 7.8f)) * .70f, R, G, B);
                float nx = dx * scale / rad, ny = dy * scale / rad, depth = 1 - nx * nx - ny * ny;
                if (depth < 0)
                    continue;
                if (dim) {
                    mark(v, 1, 46, 48, 48);
                    if (depth < .6f)
                        mark(v, 1, R, G, B);
                    continue;
                }
                float nz = root(depth);
                float dot = clamp(-.36f * nx - .45f * ny + .821f * nz);
                float highlight = 108 * sqr(sqr(sqr(dot))) + 22 * depth;
                float shade = .68f + .24f * dot + .2f * (1 - nz);
                mark(v, 1, shade * R + highlight, shade * G + highlight, shade * B + highlight);
            }
    }
    for (int i = 0; i < bytes; i += 4) {
        unsigned char *p = dst + i;
        if (!p[3])
            continue;
        if (!(flags & 2)) {
            for (int j = 0; j < 3; j++)
                p[j] = byte(p[j] * 255.f / p[3]);
        }
        if (flags & 1) {
            unsigned char temp = p[0];
            p[0] = p[2];
            p[2] = temp;
        }
    }
    return bytes;
}
