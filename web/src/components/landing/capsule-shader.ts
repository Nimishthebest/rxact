// One ray per dot against a capsule standing in soft daylight: a glossy cap over a clear body with beads inside.
// Everything is solved exactly (no ray marching), so it stays quick on ordinary laptops.
export const BEADS = 31;

export const VERTEX = `#version 300 es
in vec2 a; void main() { gl_Position = vec4(a, 0., 1.); }`;

export const FRAGMENT = `#version 300 es
precision highp float;
out vec4 color;
uniform vec2 centre;          // of the capsule, in canvas pixels from the bottom left
uniform float unit;           // the capsule's radius in pixels
uniform mat3 turn;            // capsule space -> view space; the capsule lies along x
uniform float open;           // how far the cap is pulled off
uniform float night;
uniform int samples;          // 1 = 1, 2 = 2 x 2 per pixel
uniform vec3 berry, coral;
uniform vec4 beads[${BEADS}];        // position, kind

const float BODY = .93, SEAM = .1, HALF = 1.5, BODY_FROM = -1., BEAD = .272;
const vec3 EYE = vec3(0., 0., 11.);

// iq's capsule intersection, for one lying along x from a to b
float capsule(vec3 o, vec3 d, float a, float b, float r) {
  vec3 ba = vec3(b - a, 0., 0.), oa = o - vec3(a, 0., 0.);
  float baba = dot(ba, ba), bard = dot(ba, d), baoa = dot(ba, oa), rdoa = dot(d, oa), oaoa = dot(oa, oa);
  float A = baba - bard * bard, B = baba * rdoa - baoa * bard, C = baba * oaoa - baoa * baoa - r * r * baba, h = B * B - A * C;
  if (h < 0.) return -1.;
  float t = (-B - sqrt(h)) / A, y = baoa + t * bard;
  if (y > 0. && y < baba) return t;
  vec3 oc = y <= 0. ? oa : o - vec3(b, 0., 0.);
  B = dot(d, oc); C = dot(oc, oc) - r * r; h = B * B - C;
  return h > 0. ? -B - sqrt(h) : -1.;
}
vec3 capsuleNormal(vec3 p, float a, float b) { return normalize(p - vec3(clamp(p.x, a, b), 0., 0.)); }

// the room it reflects: pale sky, warm floor, one long window upper left and a low strip on the right
float pane(vec3 d, vec3 towards, vec2 size, float soft) {
  float f = dot(d, towards); if (f <= 0.) return 0.;
  vec3 s = normalize(cross(vec3(0., 1., 0.), towards)), u = cross(towards, s);
  vec2 q = abs(vec2(dot(d, s), dot(d, u)) / f) - size;
  return smoothstep(soft, -soft, max(q.x, q.y));
}
vec3 room(vec3 d) {
  float up = d.y * .5 + .5;
  vec3 day = mix(mix(coral, vec3(1.), .55), vec3(1., .985, .985), smoothstep(.15, .75, up));
  vec3 dark = mix(vec3(.16, .04, .09), vec3(.42, .24, .33), smoothstep(.2, 1., up));
  return mix(day, dark, night);
}
float lamps(vec3 d) {
  return pane(d, normalize(vec3(-.42, .72, .55)), vec2(2.4, .17), .05) + .55 * pane(d, normalize(vec3(.9, -.15, .4)), vec2(.1, .8), .1);
}

vec3 beadColour(float kind) { return kind < .5 ? berry : kind < 1.5 ? vec3(1., .95, .93) : mix(coral, vec3(1., .42, .3), .35); }

vec4 shade(vec2 px) {
  vec2 p = (px - centre) / unit;
  mat3 back = transpose(turn);

  // soft shadow on the wall behind, tinted by the light that comes through the clear half
  vec2 a = (turn * vec3(-HALF - open, 0., 0.)).xy, b = (turn * vec3(HALF, 0., 0.)).xy, s = p - vec2(.32, -.62);
  float along = clamp(dot(s - a, b - a) / dot(b - a, b - a), 0., 1.), far = length(s - mix(a, b, along));
  float shadow = pow(smoothstep(2., .25, far), 1.6) * mix(.42, .75, night);
  vec3 tint = mix(berry * .45, mix(coral, berry, .25), smoothstep(.45, .85, along));
  tint = mix(tint, vec3(.03, .0, .015), night * .8);
  vec4 ground = vec4(tint * shadow, shadow);

  float around = clamp(dot(p - a, b - a) / dot(b - a, b - a), 0., 1.);
  if (length(p - mix(a, b, around)) > 1.35) return ground;

  vec3 ray = normalize(vec3(p, 0.) - EYE), o = back * EYE, d = back * ray;
  vec3 light = back * normalize(vec3(-.42, .72, .55));
  float edge = SEAM - open, best = 1e5; int hit = 0;

  float t = capsule(o + vec3(open, 0., 0.), d, -HALF, HALF, 1.);
  if (t > 0. && o.x + t * d.x < edge) { best = t; hit = 1; }
  t = (edge - o.x) / d.x;                                         // the cap's cut rim
  vec3 q = o + t * d;
  if (t > 0. && t < best && length(q.yz) < 1. && length(q.yz) > BODY) { best = t; hit = 2; }
  t = capsule(o, d, BODY_FROM, HALF, BODY);
  if (t > 0. && t < best && o.x + t * d.x >= edge) { best = t; hit = 3; }
  if (hit == 0) return ground;

  vec3 pos = o + best * d, n, col;
  if (hit == 2) {
    n = vec3(1., 0., 0.);
    col = mix(berry, vec3(1.), .28) * (.75 + .4 * max(dot(n, light), 0.));
    return vec4(col, 1.);
  }
  if (hit == 1) {
    n = capsuleNormal(pos + vec3(open, 0., 0.), -HALF, HALF);
    float ring = smoothstep(.028, .0, abs(pos.x - edge + .2));      // the locking groove every hard capsule has
    n = normalize(n + vec3(ring * .5 * sign(pos.x - edge + .2), 0., 0.));
    float lit = dot(n, light) * .5 + .5, facing = max(dot(n, -d), 0.), F = .045 + .955 * pow(1. - facing, 5.);
    vec3 r = turn * reflect(d, n);
    col = berry * mix(vec3(.34, .2, .32), vec3(1.22, 1.1, 1.12), lit * lit) + berry * .35 * pow(1. - facing, 2.) * vec3(1., .6, .7);
    col += coral * .22 * smoothstep(.9, .0, edge - pos.x) * max(dot(n, back * vec3(.5, -.8, .3)), 0.);   // glow from the clear half
    col = mix(mix(col, room(r), F * .8), vec3(1., .965, .955), min(lamps(r) * (.8 + F), .95));
    col *= 1. - .25 * ring;
    return vec4(col, 1.);
  }

  // the clear body: bend the ray, look for beads, then add what the surface reflects
  n = capsuleNormal(pos, BODY_FROM, HALF);
  float facing = max(dot(n, -d), 0.), F = .04 + .96 * pow(1. - facing, 5.);
  vec3 in_ = refract(d, n, 1. / 1.22);
  float leave = 6. - capsule(pos + in_ * 6., -in_, BODY_FROM, HALF, BODY);
  vec3 out_ = pos + in_ * leave, gel = mix(coral, vec3(1.), .32);
  float nearest = leave; int bead = -1;
  for (int i = 0; i < ${BEADS}; i++) {
    vec3 c = pos - beads[i].xyz; float B = dot(c, in_), h = B * B - dot(c, c) + BEAD * BEAD;
    if (h > 0.) { float x = -B - sqrt(h); if (x > 0. && x < nearest) { nearest = x; bead = i; } }
  }
  vec3 behind = -capsuleNormal(out_, BODY_FROM, HALF);
  float focus = pow(max(dot(in_, -light) * .5 + .5, 0.), 2.);
  col = mix(gel, coral, clamp(leave * .42, 0., 1.)) * (.78 + .5 * focus) + .25 * lamps(turn * reflect(in_, behind));
  col = mix(col, col * mix(vec3(.62, .4, .5), vec3(1.), .25), night * .5);
  if (out_.x < edge) col = mix(col, berry * .8, smoothstep(edge, edge - .35, out_.x));
  if (bead >= 0) {
    vec3 hitAt = pos + in_ * nearest, m = normalize(hitAt - beads[bead].xyz), base = beadColour(beads[bead].w);
    float lit = dot(m, light) * .5 + .5, wall = length(hitAt.yz) / BODY;
    vec3 c = base * mix(vec3(.66, .44, .48), vec3(1.16), lit) * mix(.62, 1., smoothstep(.1, .95, wall));
    c += .5 * pow(max(dot(reflect(in_, m), light), 0.), 40.);
    col = mix(c, col, 1. - exp(-nearest * .5));
  }
  col = mix(col, coral * vec3(.86, .5, .46), pow(1. - facing, 2.6) * .7);           // the wall is thicker seen edge on
  col *= mix(.72, 1., smoothstep(edge, edge + .16, pos.x));                         // the cap's shadow on it
  vec3 r = turn * reflect(d, n);
  col = mix(mix(col, room(r), F * .85), vec3(1., .985, .98), min(lamps(r) * (.78 + F), .95));
  return vec4(col, 1.);
}

void main() {
  vec4 sum = vec4(0.);
  for (int y = 0; y < samples; y++) for (int x = 0; x < samples; x++)
    sum += min(shade(floor(gl_FragCoord.xy) + (vec2(x, y) + .5) / float(samples)), 1.);
  sum /= float(samples * samples);
  // a little noise, so the soft shadow never shows bands
  float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) - .5;
  color = sum + vec4(vec3(grain * sum.a / 255. * 1.5), 0.);
}`;
