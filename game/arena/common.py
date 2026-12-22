"""Helpers shared by the arena modules."""
from panda3d.core import SamplerState, Texture


def tex_from(img, name, repeat=False, aniso=8):
    """Mip-mapped, anisotropic texture from a PNMImage."""
    tex = Texture(name)
    tex.load(img)
    tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setAnisotropicDegree(aniso)
    wrap = SamplerState.WM_repeat if repeat else SamplerState.WM_clamp
    tex.setWrapU(wrap)
    tex.setWrapV(wrap)
    return tex
