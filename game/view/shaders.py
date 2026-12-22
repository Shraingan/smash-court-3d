"""Custom GLSL lighting: sun with PCF shadows + hemisphere ambient + spec + rim."""
from panda3d.core import Shader

VERT = """
#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
uniform mat4 p3d_ViewMatrixInverse;
uniform mat4 p3d_ModelMatrix;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec4 p3d_Color;
in vec2 p3d_MultiTexCoord0;
uniform struct p3d_LightSourceParameters {
  vec4 color;
  vec4 position;
  sampler2DShadow shadowMap;
  mat4 shadowViewMatrix;
} p3d_LightSource[1];
out vec3 v_pos;
out vec3 v_nrm;
out vec4 v_col;
out vec2 v_uv;
out vec4 v_shadow;
out vec3 v_wnrm;
out vec3 v_wpos;
out vec3 v_wcam;
void main() {
  vec4 vp = p3d_ModelViewMatrix * p3d_Vertex;
  v_pos = vp.xyz;
  v_nrm = normalize(p3d_NormalMatrix * p3d_Normal);
  v_wnrm = normalize(mat3(p3d_ModelMatrix) * p3d_Normal);
  v_wpos = (p3d_ModelMatrix * p3d_Vertex).xyz;
  v_wcam = (p3d_ViewMatrixInverse * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
  v_col = p3d_Color;
  v_uv = p3d_MultiTexCoord0;
  v_shadow = p3d_LightSource[0].shadowViewMatrix * vp;
  gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

FRAG = """
#version 130
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform struct p3d_LightSourceParameters {
  vec4 color;
  vec4 position;
  sampler2DShadow shadowMap;
  mat4 shadowViewMatrix;
} p3d_LightSource[1];
uniform vec3 u_sky;
uniform vec3 u_ground;
uniform float u_gloss;
uniform float u_spec;
uniform float u_unlit;
uniform float u_shadow_on;
uniform vec3 u_rim;
uniform vec3 u_spot0;
uniform vec3 u_spot1;
in vec3 v_pos;
in vec3 v_nrm;
in vec4 v_col;
in vec2 v_uv;
in vec4 v_shadow;
in vec3 v_wnrm;
in vec3 v_wpos;
in vec3 v_wcam;
out vec4 o_color;

float shadowPCF(vec4 sc) {
  vec3 p = sc.xyz / sc.w;
  if (p.x < 0.0 || p.x > 1.0 || p.y < 0.0 || p.y > 1.0) return 1.0;
  float s = 0.0;
  float d = 1.0 / 2048.0;
  for (int x = -1; x <= 1; x++)
    for (int y = -1; y <= 1; y++)
      s += texture(p3d_LightSource[0].shadowMap, vec3(p.xy + vec2(x, y) * d * 1.3, p.z - 0.0008));
  return s / 9.0;
}

void main() {
  vec4 base = texture(p3d_Texture0, v_uv) * v_col * p3d_ColorScale;
  if (base.a < 0.02) discard;
  if (u_unlit > 0.5) { o_color = base; return; }
  vec3 N = normalize(v_nrm);
  vec3 WN = normalize(v_wnrm);
  if (!gl_FrontFacing) { N = -N; WN = -WN; }
  vec3 V = normalize(-v_pos);
  vec3 L = normalize(p3d_LightSource[0].position.xyz);
  float raw_ndl = dot(N, L);
  float wrap = 0.14;
  float ndl_wrap = clamp((raw_ndl + wrap) / (1.0 + wrap), 0.0, 1.0);
  float sh = (u_shadow_on > 0.5) ? shadowPCF(v_shadow) : 1.0;
  vec3 H = normalize(L + V);
  float spec = pow(max(dot(N, H), 0.0), u_gloss) * u_spec * smoothstep(0.0, 0.12, raw_ndl);
  float hemi = clamp(WN.z * 0.5 + 0.5, 0.0, 1.0);
  vec3 amb = mix(u_ground, u_sky, hemi);
  // two broad overhead arena lights (soft point lights + subtle secondary specular glint)
  vec3 wv = v_wcam - v_wpos;
  vec3 WV = wv / max(length(wv), 0.001);
  vec3 extra = vec3(0.0);
  vec3 spot_spec = vec3(0.0);
  float spot_gloss = max(8.0, u_gloss * 0.85);
  for (int i = 0; i < 2; i++) {
    vec3 lp = (i == 0) ? u_spot0 : u_spot1;
    vec3 dl = lp - v_wpos;
    float dist = max(length(dl), 0.001);
    vec3 wl = dl / dist;
    float atten = 1.0 / (1.0 + 0.012 * dist * dist);
    float wndl = max(dot(WN, wl), 0.0);
    extra += vec3(1.0, 0.97, 0.90) * (wndl * atten) * 0.52;
    vec3 wh = normalize(wl + WV);
    float sp = pow(max(dot(WN, wh), 0.0), spot_gloss) * u_spec * smoothstep(0.0, 0.10, wndl);
    spot_spec += vec3(1.0, 0.98, 0.93) * (sp * atten) * 0.42;
  }
  float rim = pow(1.0 - max(dot(N, V), 0.0), 3.2) * (0.11 + 0.09 * hemi);
  vec3 sun_col = p3d_LightSource[0].color.rgb;
  vec3 lit = base.rgb * (amb + extra + sun_col * ndl_wrap * sh) + sun_col * (spec * sh) + spot_spec + rim * u_sky + pow(1.0 - max(dot(N, V), 0.0), 2.0) * u_rim;
  o_color = vec4(lit, base.a);
}
"""


def make_shader():
    return Shader.make(Shader.SL_GLSL, VERT, FRAG)


def apply_defaults(np):
    np.setShaderInput("u_sky", (0.48, 0.53, 0.62))
    np.setShaderInput("u_ground", (0.23, 0.21, 0.18))
    np.setShaderInput("u_gloss", 24.0)
    np.setShaderInput("u_spec", 0.18)
    np.setShaderInput("u_unlit", 0.0)
    np.setShaderInput("u_shadow_on", 1.0)
    np.setShaderInput("u_rim", (0.0, 0.0, 0.0))
    np.setShaderInput("u_spot0", (0.0, -4.0, 11.0))
    np.setShaderInput("u_spot1", (0.0, 4.0, 11.0))


def unlit(np):
    np.setShaderInput("u_unlit", 1.0)


def glossy(np, gloss=60.0, spec=0.5):
    np.setShaderInput("u_gloss", gloss)
    np.setShaderInput("u_spec", spec)
