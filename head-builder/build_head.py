"""Turn one portrait into a talking 3D head with LAM. Run inside the LAM folder on a machine with an NVIDIA GPU.
Usage: python build_head.py portrait.png name [motion clip]"""
import os
import shutil
import sys
import time
import types
from pathlib import Path

# app_lam imports its web page toolkit at the top; the build itself never uses it.
sys.modules.setdefault("gradio", types.SimpleNamespace(Error=RuntimeError))
portrait, name = os.path.abspath(sys.argv[1]), sys.argv[2]
clip = sys.argv[3] if len(sys.argv) > 3 else None
sys.argv = sys.argv[:1]
sys.path.insert(0, os.getcwd())
os.environ.update(APP_ENABLED="1", APP_MODEL_NAME="./model_zoo/lam_models/releases/lam/lam-20k/step_045500/",
                  APP_INFER="./configs/inference/lam-20k-8gpu.yaml", APP_TYPE="infer.lam", NUMBA_THREADING_LAYER="omp")

import numpy as np
import torch
from PIL import Image

import app_lam
from lam.runners.infer.head_utils import prepare_motion_seqs, preprocess_image
from tools.flame_tracking_single_image import FlameTrackingSingleImage
from tools.generateARKITGLBWithBlender import generate_glb

out = Path("output/heads") / name
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
t = time.time()
step = lambda s: print(f"STEP {s} {time.time() - t:.0f}s, peak GPU {torch.cuda.max_memory_allocated() / 2**30:.1f} GB", flush=True)

zoo = "./model_zoo/flame_tracking_models"
track = FlameTrackingSingleImage(output_dir=f"output/tracking_{name}", alignment_model_path=f"{zoo}/68_keypoints_model.pkl",
                                 vgghead_model_path=f"{zoo}/vgghead/vgg_heads_l.trcd", human_matting_path=f"{zoo}/matting/stylematte_synth.pt",
                                 facebox_model_path=f"{zoo}/FaceBoxesV2.pth", detect_iris_landmarks=False)
raw = str(out / "raw.png")
Image.open(portrait).convert("RGB").save(raw)
assert track.preprocess(raw) == 0, "could not find a face"
step("face found")
assert track.optimize() == 0, "could not fit the face"
code, fitted = track.export()
assert code == 0, "could not export the fit"
step("face fitted")
del track
torch.cuda.empty_cache()

cfg, _ = app_lam.parse_configs()
image, _, _, shape = preprocess_image(f"{fitted}/images/00000_00.png", mask_path=f"{fitted}/fg_masks/00000_00.png", intr=None, pad_ratio=0,
                                      bg_color=1.0, max_tgt_size=None, aspect_standard=1.0, enlarge_ratio=[1.0, 1.0],
                                      render_tgt_size=cfg.source_size, multiply=14, need_mask=True, get_shape_param=True)
Image.fromarray((image[0].permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8)).save(out / "input.png")
clips = sorted(p for p in Path("assets/sample_motion/export").iterdir() if p.is_dir() and not p.name.startswith("."))
print("motion clips", [c.name for c in clips])
clip = clip or clips[0].name
motion = prepare_motion_seqs(f"assets/sample_motion/export/{clip}/flame_param", None, save_root=str(out), fps=30, bg_color=1.0, aspect_standard=1.0,
                             enlarge_ratio=[1.0, 1, 0], render_image_res=cfg.render_size, multiply=16, need_mask=False, vis_motion=False,
                             shape_param=shape, test_sample=False, cross_id=False, src_driven=[name, clip])
motion["flame_params"]["betas"] = shape.unsqueeze(0)

lam = app_lam._build_model(cfg).to("cuda").eval()
step("model loaded")
n = 150  # five seconds is enough to judge it
with torch.no_grad():
    res = lam.infer_single_view(image.unsqueeze(0).to("cuda", torch.float32), None, None,
                                render_c2ws=motion["render_c2ws"][:, :n].cuda(), render_intrs=motion["render_intrs"][:, :n].cuda(),
                                render_bg_colors=motion["render_bg_colors"][:, :n].cuda(),
                                flame_params={k: (v[:, :n] if k != "betas" else v).cuda() for k, v in motion["flame_params"].items()})
step("head built")

kit = out / name
kit.mkdir()
mesh = lam.renderer.flame_model.save_shaped_mesh(shape.unsqueeze(0).cuda(), fd=str(kit))
res["cano_gs_lst"][0].save_ply(str(kit / "offset.ply"), rgb2sh=False, offset2xyz=True)
rgb, mask = res["comp_rgb"].cpu().numpy(), res["comp_mask"].cpu().numpy()
mask[mask < 0.5] = 0
app_lam.save_images2video((np.clip(rgb * mask + 1 - mask, 0, 1) * 255).astype(np.uint8), str(out / "preview.mp4"), 30)
generate_glb(input_mesh=Path(mesh), template_fbx=Path("assets/sample_oac/template_file.fbx"), output_glb=kit / "skin.glb",
             blender_exec=Path(os.environ["BLENDER"]))
shutil.copy("assets/sample_oac/animation.glb", kit)
os.remove(mesh)
shutil.make_archive(str(out / name), "zip", out, name)
step("packaged")
print("FILES", {p.name: p.stat().st_size for p in sorted(kit.iterdir())})
