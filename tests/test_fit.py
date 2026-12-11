from modellocker import fit

GB = 10**9


def test_small_gguf_fits_gpu_and_ignores_mmproj():
    r = fit.assess("llm/coding", [("Ornith-1.5-9B-Q5_K_M.gguf", int(6.9 * GB)), ("mmproj-BF16.gguf", 1 * GB),
                                  ("README.md", 1000)])
    assert (r["level"], r["mark"]) == ("gpu", "✓")
    assert "mmproj" not in r["tip"]


def test_moe_offload_sums_shards_and_picks_best_variant():
    files = [("Chat-27B-IQ3_XXS.gguf", 11 * GB), ("Chat-27B-UD-Q4_K_XL.gguf", 17 * GB)]
    r = fit.assess("llm/general", files)
    assert r["level"] == "gpu"          # the 3-bit file fits; listed first
    assert r["tip"].splitlines()[1].startswith("Chat-27B-IQ3_XXS.gguf")
    shards = [(f"UD-Q4_K_XL/Ornith-122B-UD-Q4_K_XL-0000{i}-of-00003.gguf", int(26.6 * GB)) for i in (1, 2, 3)]
    r = fit.assess("llm/coding", shards)
    assert (r["level"], r["mark"]) == ("no", "✗")
    assert "79.8 GB" in r["tip"]


def test_image_bundle_excludes_encoders_and_vae():
    files = [("qwen_image_2.1_int8_convrot.safetensors", 20 * GB), ("qwen3vl_8b_int8_convrot.safetensors", 9 * GB),
             ("qwen_image_2.1_vae_bf16.safetensors", 1 * GB)]
    r = fit.assess("image/checkpoints", files)
    assert r["level"] == "offload"
    assert "qwen3vl" not in r["tip"] and "vae" not in r["tip"]


def test_estimate_and_unknown():
    assert fit.assess("video", [], est_gb=8.0)["level"] == "gpu"
    assert fit.assess("video", [], est_gb=None)["mark"] == "?"
