#include <math.h>
#include <poll.h>
#include <pulse/error.h>
#include <pulse/simple.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define RATE 48000
#define BLOCK 256
#define BANDS 24
#define FFT 2048
#define LINE 4096
#define AHEAD 192
#define TAU 6.28318530718f

enum {
    PREAMP, BASS, CLARITY, WARMTH, DIALOGUE, DYNAMIC, BOOST, WIDTH, SURROUND,
    AMBIENCE, ROOM, SPIN, SPEED, KARAOKE, FILTER, BYPASS,
    EQ0, EQ1, EQ2, EQ3, EQ4, EQ5, EQ6, EQ7, EQ8, EQ9, COUNT
};

static const char *NAMES[COUNT] = {
    "preamp", "bass", "clarity", "warmth", "dialogue", "dynamic", "boost", "width", "surround",
    "ambience", "room", "spin", "speed", "karaoke", "filter", "bypass",
    "eq0", "eq1", "eq2", "eq3", "eq4", "eq5", "eq6", "eq7", "eq8", "eq9"
};

static const float EQ_FREQ[10] = {62.5f, 121.5f, 225, 416.5f, 770.5f, 1425, 2645, 4895, 9060, 13885};

static float want[COUNT], now[COUNT];

typedef struct { float b0, b1, b2, a1, a2, z1[2], z2[2]; } Biquad;

enum { PEAK, LOWSHELF, HIGHSHELF, LOWPASS, HIGHPASS };

static void design(Biquad *f, int type, float freq, float q, float db) {
    float A = powf(10, db / 40), w = TAU * freq / RATE;
    float c = cosf(w), alpha = sinf(w) / (2 * q), r = 2 * sqrtf(A) * alpha;
    float b0, b1, b2, a0, a1, a2;
    if (type == PEAK) {
        b0 = 1 + alpha * A; b1 = -2 * c; b2 = 1 - alpha * A;
        a0 = 1 + alpha / A; a1 = -2 * c; a2 = 1 - alpha / A;
    } else if (type == LOWSHELF) {
        b0 = A * ((A + 1) - (A - 1) * c + r); b1 = 2 * A * ((A - 1) - (A + 1) * c);
        b2 = A * ((A + 1) - (A - 1) * c - r); a0 = (A + 1) + (A - 1) * c + r;
        a1 = -2 * ((A - 1) + (A + 1) * c); a2 = (A + 1) + (A - 1) * c - r;
    } else if (type == HIGHSHELF) {
        b0 = A * ((A + 1) + (A - 1) * c + r); b1 = -2 * A * ((A - 1) + (A + 1) * c);
        b2 = A * ((A + 1) + (A - 1) * c - r); a0 = (A + 1) - (A - 1) * c + r;
        a1 = 2 * ((A - 1) - (A + 1) * c); a2 = (A + 1) - (A - 1) * c - r;
    } else {
        float k = type == LOWPASS ? 1 - c : 1 + c;
        b0 = k / 2; b1 = type == LOWPASS ? k : -k; b2 = k / 2;
        a0 = 1 + alpha; a1 = -2 * c; a2 = 1 - alpha;
    }
    f->b0 = b0 / a0; f->b1 = b1 / a0; f->b2 = b2 / a0; f->a1 = a1 / a0; f->a2 = a2 / a0;
}

static inline float run(Biquad *f, int ch, float x) {
    float y = f->b0 * x + f->z1[ch];
    f->z1[ch] = f->b1 * x - f->a1 * y + f->z2[ch];
    f->z2[ch] = f->b2 * x - f->a2 * y;
    return y;
}

typedef struct { float data[LINE]; unsigned pos; } Delay;

static inline void push(Delay *d, float x) { d->data[++d->pos % LINE] = x; }

static inline float tap(const Delay *d, float samples) {
    unsigned whole = (unsigned)samples;
    float frac = samples - whole;
    float a = d->data[(d->pos - whole) % LINE], b = d->data[(d->pos - whole - 1) % LINE];
    return a + (b - a) * frac;
}

static Biquad eq[10], bass_shelf, bass_low, bass_clean, bass_top, clear_hp, clear_shelf,
    voice_peak, vocal_hp, vocal_lp, side_hp, decor_hp, cross_lp, rear_lp, fun_a, fun_b;
static Delay width_line, cross_l, cross_r, rear_line, spin_line, fun_l, fun_r;

typedef struct { float data[2048]; int size, pos; float store; } Comb;
static Comb combs[2][8], passes[2][4];

static const int COMB_SIZE[8] = {1215, 1293, 1390, 1476, 1548, 1623, 1695, 1760};
static const int PASS_SIZE[4] = {605, 480, 371, 245};

static void setup_reverb(void) {
    for (int ch = 0; ch < 2; ch++) {
        for (int i = 0; i < 8; i++) combs[ch][i].size = COMB_SIZE[i] + ch * 25;
        for (int i = 0; i < 4; i++) passes[ch][i].size = PASS_SIZE[i] + ch * 25;
    }
}

static void reverb(float in, float room, float *left, float *right) {
    float feedback = 0.70f + room * 0.27f, out[2] = {0, 0};
    for (int ch = 0; ch < 2; ch++) {
        for (int i = 0; i < 8; i++) {
            Comb *c = &combs[ch][i];
            float y = c->data[c->pos];
            c->store = y * 0.7f + c->store * 0.3f;
            c->data[c->pos] = in + c->store * feedback;
            c->pos = (c->pos + 1) % c->size;
            out[ch] += y;
        }
        for (int i = 0; i < 4; i++) {
            Comb *a = &passes[ch][i];
            float y = a->data[a->pos];
            a->data[a->pos] = out[ch] + y * 0.5f;
            a->pos = (a->pos + 1) % a->size;
            out[ch] = y - out[ch];
        }
    }
    *left = out[0];
    *right = out[1];
}

static float db(float value) { return powf(10, value / 20); }

static void update(void) {
    for (int i = 0; i < COUNT; i++) {
        if (i == FILTER) now[i] = want[i];
        else now[i] += (want[i] - now[i]) * 0.2f;
    }
    for (int i = 0; i < 10; i++) design(&eq[i], PEAK, EQ_FREQ[i], 1.4f, now[EQ0 + i]);
    design(&bass_shelf, LOWSHELF, 95, 0.707f, now[BASS] * 9);
    design(&clear_shelf, HIGHSHELF, 7500, 0.707f, now[CLARITY] * 5);
    design(&voice_peak, PEAK, 2200, 0.8f, now[DIALOGUE] * 8);
    int filter = (int)want[FILTER];
    if (filter == 1) {
        design(&fun_a, LOWPASS, 520, 1.3f, 0); design(&fun_b, LOWPASS, 900, 0.707f, 0);
    } else if (filter == 2) {
        design(&fun_a, LOWPASS, 750, 0.707f, 0); design(&fun_b, LOWPASS, 1400, 0.707f, 0);
    } else if (filter == 3) {
        design(&fun_a, HIGHPASS, 450, 0.9f, 0); design(&fun_b, LOWPASS, 3000, 0.9f, 0);
    } else {
        design(&fun_a, HIGHPASS, 70, 0.707f, 0); design(&fun_b, LOWPASS, 8500, 0.707f, 0);
    }
}

static void setup(void) {
    setup_reverb();
    design(&bass_low, LOWPASS, 120, 0.707f, 0);
    design(&bass_clean, HIGHPASS, 90, 0.707f, 0);
    design(&bass_top, LOWPASS, 320, 0.707f, 0);
    design(&clear_hp, HIGHPASS, 3500, 0.707f, 0);
    design(&vocal_hp, HIGHPASS, 180, 0.707f, 0);
    design(&vocal_lp, LOWPASS, 7000, 0.707f, 0);
    design(&side_hp, HIGHPASS, 200, 0.707f, 0);
    design(&decor_hp, HIGHPASS, 400, 0.707f, 0);
    design(&cross_lp, LOWPASS, 1600, 0.707f, 0);
    design(&rear_lp, LOWPASS, 6000, 0.707f, 0);
    want[SPEED] = now[SPEED] = 0.5f;
    want[ROOM] = now[ROOM] = 0.5f;
    update();
}

static float noise(void) {
    static unsigned seed = 22222;
    seed = seed * 196314165u + 907633515u;
    return seed / 2147483648.0f - 1.0f;
}

static void effects(float *left, float *right) {
    static float spin_phase, wobble, env, loud, shade_l, shade_r, crackle;
    float l = *left, r = *right;

    float boost_max = 0;
    for (int i = 0; i < 10; i++) if (now[EQ0 + i] > boost_max) boost_max = now[EQ0 + i];
    float pre = db(now[PREAMP] - boost_max * 0.25f - now[BASS]);
    l *= pre; r *= pre;

    for (int i = 0; i < 10; i++) { l = run(&eq[i], 0, l); r = run(&eq[i], 1, r); }

    l = run(&bass_shelf, 0, l); r = run(&bass_shelf, 1, r);
    float low = run(&bass_low, 0, (l + r) * 0.5f);
    float harmonics = run(&bass_top, 0, run(&bass_clean, 0, fabsf(low)));
    l += harmonics * now[BASS] * 0.9f; r += harmonics * now[BASS] * 0.9f;

    float warm = now[WARMTH];
    l += (tanhf(l * 2.2f + 0.15f) / 2.0f - 0.0744f - l) * warm * 0.8f;
    r += (tanhf(r * 2.2f + 0.15f) / 2.0f - 0.0744f - r) * warm * 0.8f;

    l += tanhf(run(&clear_hp, 0, l) * 3) * 0.3f * now[CLARITY];
    r += tanhf(run(&clear_hp, 1, r) * 3) * 0.3f * now[CLARITY];
    l = run(&clear_shelf, 0, l); r = run(&clear_shelf, 1, r);

    float mid = (l + r) * 0.5f;
    float voice = run(&voice_peak, 0, mid) - mid;
    l += voice; r += voice;

    mid = (l + r) * 0.5f;
    float vocal = run(&vocal_lp, 0, run(&vocal_hp, 0, mid)) * now[KARAOKE];
    l -= vocal; r -= vocal;

    mid = (l + r) * 0.5f;
    float side = (l - r) * 0.5f;
    push(&width_line, mid);
    float air = run(&decor_hp, 0, tap(&width_line, 530));
    side += (run(&side_hp, 0, side) * 1.2f + air * 0.18f) * now[WIDTH];
    float trim = 1.0f / (1.0f + now[WIDTH] * 0.2f);
    l = (mid + side) * trim; r = (mid - side) * trim;

    push(&cross_l, l); push(&cross_r, r);
    push(&rear_line, (l - r) * 0.5f);
    float to_left = run(&cross_lp, 0, tap(&cross_r, 13));
    float to_right = run(&cross_lp, 1, tap(&cross_l, 13));
    float rear = run(&rear_lp, 0, tap(&rear_line, 620));
    float wall_l = tap(&cross_l, 340) * 0.14f + tap(&cross_r, 910) * 0.10f;
    float wall_r = tap(&cross_r, 385) * 0.14f + tap(&cross_l, 1010) * 0.10f;
    float around_l = (l + to_left * 0.35f + rear * 1.1f + wall_l) * 0.78f;
    float around_r = (r + to_right * 0.35f - rear * 1.1f + wall_r) * 0.78f;
    l += (around_l - l) * now[SURROUND];
    r += (around_r - r) * now[SURROUND];

    spin_phase += TAU / ((20 - now[SPEED] * 16) * RATE);
    if (spin_phase > TAU) spin_phase -= TAU;
    float s = sinf(spin_phase), behind = fmaxf(0, -cosf(spin_phase));
    mid = (l + r) * 0.5f;
    push(&spin_line, mid);
    float ear_l = tap(&spin_line, fmaxf(0, s) * 32), ear_r = tap(&spin_line, fmaxf(0, -s) * 32);
    shade_l += (ear_l - shade_l) * (1 - fmaxf(0, s) * 0.7f - behind * 0.5f * (1 - fmaxf(0, s) * 0.7f));
    shade_r += (ear_r - shade_r) * (1 - fmaxf(0, -s) * 0.7f - behind * 0.5f * (1 - fmaxf(0, -s) * 0.7f));
    float spin_l = shade_l * sqrtf(1 - 0.85f * s), spin_r = shade_r * sqrtf(1 + 0.85f * s);
    l += (spin_l - l) * now[SPIN];
    r += (spin_r - r) * now[SPIN];

    int filter = (int)now[FILTER];
    float level = fmaxf(fabsf(l), fabsf(r));
    loud += (level - loud) * (level > loud ? 0.01f : 0.00005f);
    if (filter) {
        wobble += 1.0f / RATE;
        if (wobble > 100) wobble -= 100;
        float sway = filter == 1 ? 150 + 120 * sinf(TAU * 0.7f * wobble)
                   : filter == 4 ? 90 + 70 * sinf(TAU * 0.56f * wobble) : 0;
        push(&fun_l, l); push(&fun_r, r);
        l = run(&fun_a, 0, tap(&fun_l, sway));
        r = run(&fun_a, 1, tap(&fun_r, sway));
        l = run(&fun_b, 0, l); r = run(&fun_b, 1, r);
        if (filter == 3) l = r = tanhf((l + r) * 1.8f) * 0.55f;
        if (filter == 4) {
            if (noise() > 0.99985f) crackle = noise() * 0.5f;
            crackle *= 0.93f;
            float dust = (crackle + noise() * 0.012f) * fminf(1, loud * 4);
            l += dust; r += dust;
        }
    }

    float amount = fmaxf(now[AMBIENCE], filter == 2 ? 0.4f : 0);
    float wet_l, wet_r;
    reverb((l + r) * 0.015f, now[ROOM], &wet_l, &wet_r);
    float wet = amount * 1.1f;
    l = l * (1 - amount * 0.25f) + wet_l * wet;
    r = r * (1 - amount * 0.25f) + wet_r * wet;

    level = fmaxf(fabsf(l), fabsf(r));
    env += (level - env) * (level > env ? 0.0026f : 0.0001f);
    float over = 20 * log10f(env + 1e-9f) + 16;
    float ratio = 1 + now[DYNAMIC] * 3;
    float squeeze = over > 0 ? -over * (1 - 1 / ratio) : 0;
    float gain = db(squeeze + now[DYNAMIC] * 10 + now[BOOST] * 12);
    *left = l * gain;
    *right = r * gain;
}

static void limit(float *left, float *right) {
    static Delay dl, dr;
    static float gain = 1, floor_gain = 1;
    static int hold;
    float peak = fmaxf(fabsf(*left), fabsf(*right));
    float need = peak > 0.95f ? 0.95f / peak : 1;
    if (need <= floor_gain) { floor_gain = need; hold = AHEAD * 2; }
    else if (hold > 0) hold--;
    else floor_gain += (need - floor_gain) * 0.0002f;
    gain += (floor_gain - gain) * (floor_gain < gain ? 0.025f : 0.002f);
    push(&dl, *left); push(&dr, *right);
    *left = fmaxf(-0.98f, fminf(0.98f, tap(&dl, AHEAD) * gain));
    *right = fmaxf(-0.98f, fminf(0.98f, tap(&dr, AHEAD) * gain));
}

static void process(float *frames, int count) {
    static Delay dry_l, dry_r;
    static float mix;
    update();
    for (int i = 0; i < count; i++) {
        float l = frames[i * 2], r = frames[i * 2 + 1];
        push(&dry_l, l); push(&dry_r, r);
        effects(&l, &r);
        limit(&l, &r);
        mix += (want[BYPASS] - mix) * 0.002f;
        frames[i * 2] = l + (tap(&dry_l, AHEAD) - l) * mix;
        frames[i * 2 + 1] = r + (tap(&dry_r, AHEAD) - r) * mix;
    }
}

static void spectrum(const float *samples) {
    static float re[FFT], im[FFT];
    for (int i = 0, j = 0; i < FFT; i++) {
        float window = 0.5f - 0.5f * cosf(TAU * i / (FFT - 1));
        re[j] = samples[i] * window;
        im[j] = 0;
        int bit = FFT >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
    }
    for (int len = 2; len <= FFT; len <<= 1) {
        float wr = cosf(-TAU / len), wi = sinf(-TAU / len);
        for (int i = 0; i < FFT; i += len) {
            float cr = 1, ci = 0;
            for (int k = i; k < i + len / 2; k++) {
                int m = k + len / 2;
                float vr = re[m] * cr - im[m] * ci, vi = re[m] * ci + im[m] * cr;
                re[m] = re[k] - vr; im[m] = im[k] - vi;
                re[k] += vr; im[k] += vi;
                float t = cr * wr - ci * wi;
                ci = cr * wi + ci * wr;
                cr = t;
            }
        }
    }
    printf("M");
    float edge = 40;
    for (int b = 0; b < BANDS; b++) {
        float next = 40 * powf(400, (b + 1.0f) / BANDS), best = 0;
        int first = edge * FFT / RATE, last = next * FFT / RATE;
        for (int k = first; k <= last; k++) best = fmaxf(best, hypotf(re[k], im[k]) * 4 / FFT);
        float value = (20 * log10f(best + 1e-9f) + 66) / 60;
        printf(" %.3f", fmaxf(0, fminf(1, value)));
        edge = next;
    }
    printf("\n");
    fflush(stdout);
}

static int meter;

static int command(char *line) {
    char name[32];
    float value;
    if (!strcmp(line, "quit")) return 0;
    if (sscanf(line, "%31s %f", name, &value) != 2 || !isfinite(value)) return 1;
    if (!strcmp(name, "meter")) meter = value > 0;
    for (int i = 0; i < COUNT; i++)
        if (!strcmp(name, NAMES[i])) want[i] = value;
    return 1;
}

/* returns 0 on "quit", -1 when the app disappeared */
static int commands(void) {
    static char buffer[8192];
    static int used;
    struct pollfd input = {0, POLLIN, 0};
    while (poll(&input, 1, 0) > 0) {
        int got = read(0, buffer + used, sizeof buffer - 1 - used);
        if (got <= 0) return -1;
        used += got;
        buffer[used] = 0;
        char *start = buffer, *end;
        while ((end = strchr(start, '\n'))) {
            *end = 0;
            if (!command(start)) return 0;
            start = end + 1;
        }
        used -= start - buffer;
        memmove(buffer, start, used);
        if (used >= (int)sizeof buffer - 1) used = 0;
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "usage: engine source sink latency_ms [app.py]\n");
        return 2;
    }
    int latency = atoi(argv[3]), error = 0;
    pa_sample_spec spec = {PA_SAMPLE_FLOAT32NE, RATE, 2};
    unsigned block = BLOCK * 2 * sizeof(float);
    pa_buffer_attr record = {(unsigned)-1, (unsigned)-1, (unsigned)-1, (unsigned)-1, block};
    pa_buffer_attr play = {(unsigned)-1, RATE / 1000 * latency * 2 * sizeof(float),
                           (unsigned)-1, block, (unsigned)-1};
    pa_simple *in = pa_simple_new(NULL, "Timber", PA_STREAM_RECORD, argv[1], "Timber input",
                                  &spec, NULL, &record, &error);
    pa_simple *out = in ? pa_simple_new(NULL, "Timber", PA_STREAM_PLAYBACK, argv[2], "Timber output",
                                        &spec, NULL, &play, &error) : NULL;
    if (!in || !out) {
        fprintf(stderr, "engine: %s\n", pa_strerror(error));
        return 1;
    }
    setup();

    static float frames[BLOCK * 2], history[FFT];
    int since = 0, blocks = 0, state;
    while ((state = commands()) > 0) {
        if (pa_simple_read(in, frames, sizeof frames, &error) < 0) break;
        process(frames, BLOCK);
        if (pa_simple_write(out, frames, sizeof frames, &error) < 0) break;

        memmove(history, history + BLOCK, (FFT - BLOCK) * sizeof(float));
        for (int i = 0; i < BLOCK; i++)
            history[FFT - BLOCK + i] = (frames[i * 2] + frames[i * 2 + 1]) * 0.5f;
        since += BLOCK;
        if (meter && since >= RATE / 30) { spectrum(history); since = 0; }

        if (++blocks % 200 == 0) {
            pa_usec_t waiting = pa_simple_get_latency(in, &error);
            if (waiting != (pa_usec_t)-1 && waiting > 200000) pa_simple_flush(in, &error);
        }
    }

    pa_simple_free(in);
    pa_simple_free(out);
    if (state < 0 && argc > 4) execl("/usr/bin/python3", "python3", argv[4], "--restore", (char *)NULL);
    if (state > 0) {
        fprintf(stderr, "engine: %s\n", pa_strerror(error));
        return 1;
    }
    return 0;
}
