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


TWO_3090 = fit.Runner("ws", 48, 128, (fit.Gpu("RTX 3090", 24, 936), fit.Gpu("RTX 3090", 24, 936)))


def test_language_models_split_across_gpus_image_models_use_one():
    llm = fit.place("llm/general", 40, TWO_3090)
    assert llm["level"] == "gpu" and llm["gpus_used"] == 2 and llm["ram"] == 0
    img = fit.place("image/checkpoints", 40, TWO_3090)
    assert img["level"] == "offload" and img["gpus_used"] == 1 and img["one_gpu"] and img["ram"] > 15
    assert "one GPU" in fit.describe(img)


def test_speed_estimate_from_bandwidth_and_moe():
    dense = fit.place("llm/general", 20, TWO_3090)["tps"]
    assert 20 < dense < 40                                   # ~27 tok/s for 20 GB on 3090s
    moe = fit.place("llm/general", 20, TWO_3090, fit.active_ratio("30B", "3B"))["tps"]
    assert moe > 3 * dense
    spill = fit.place("llm/general", 60, TWO_3090)
    assert spill["level"] == "offload" and spill["tps"] < dense / 5
    assert fit.place("image/checkpoints", 10, TWO_3090)["tps"] is None      # no token speed for image models
    unknown = fit.Runner("x", 24, 64, (fit.Gpu("Mystery card", 24, 0),))
    assert fit.place("llm/general", 10, unknown)["tps"] is None             # no bandwidth, no guess
    assert fit.speed_text(27.4) == "~27 tok/s" and fit.speed_text(3.21) == "~3.2 tok/s"


def test_unified_memory_is_one_pool_and_cpu_only_runs():
    mac = fit.Runner("mac", 36, 48, (fit.Gpu("M3 Max", 36, 400),), unified=True)
    assert mac.spill_gb == 0 and fit.place("llm/general", 40, mac)["level"] == "no"
    cpu = fit.Runner("nas", 0, 64)
    p = fit.place("llm/general", 5, cpu)
    assert p["level"] == "offload" and p["gpus_used"] == 0 and p["tps"] and "CPU" in fit.describe(p)


def test_known_gpus_and_active_ratio():
    assert fit.known_gpu("NVIDIA GeForce RTX 4070 Ti SUPER")[0] == "RTX 4070 Ti SUPER"
    assert fit.known_gpu("NVIDIA GeForce RTX 4070")[0] == "RTX 4070"
    assert fit.known_gpu("Apple M3 Max")[0] == "M3 Max" and fit.known_gpu("potato") is None
    assert fit.active_ratio(name="Qwen3-30B-A3B-GGUF") == 0.1 and fit.active_ratio("8B", "") == 1.0
