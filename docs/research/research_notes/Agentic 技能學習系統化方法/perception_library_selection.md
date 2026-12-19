# Choosing base perception/manipulation libraries for agent-built robot skills, and how an LLM agent can select them systematically (2024–2026)

Research notes, 2026-12-11. Scope: segmentation/grounding, 6D pose (model-based / model-free), depth, tracking; industrial practice (NVIDIA GB300 tray, Isaac ROS); agent tool/model-selection research; a selection protocol for OpenArm + O6 + ZED2i skills (pour water, HDMI insertion, tray packing).

Source-access caveat: bop.felk.cvut.cz (BOP leaderboards and the BOP 2025 awards page) did not respond during this session (three timeouts). BOP 2025 per-track winners and leaderboard numbers are therefore only available from search-result snippets and are flagged as unverified below.

---

## Q1. State of the art with numbers (segmentation, 6D pose, depth, tracking; BOP 2024/2025; realistic mm errors; fit per task; licenses)

### Takeaway
Benchmarks say generalist unseen-object 6D pose (FreeZeV2.1 82.1 AR, Co-op 77.1, FoundationPose 73.4 on BOP-Classic-Core) is now close to seen-object methods (85.6 AR). But BOP's "correct" pose thresholds run from 5% to 50% of the object diameter, which is centimetre-scale for most parts. Industrial datasets drop sharply (FoundationPose 0.547 mAP on XYZ-IBD), and passing ADD(-S) does not guarantee task success. Mm-level work (HDMI) therefore needs task-specific specialists (DOPER-style), stereo rather than monocular depth, and a contact-based final stage. Pouring and packing can mostly run on generalists (SAM 3 + FoundationPose + stereo depth). Licenses differ sharply: FoundationPose's GitHub release is non-commercial. SAM 3, Depth Anything 3 Metric-L and MoGe-2 are commercial-friendly.

### Cited Findings

**BOP metric definitions (needed to read any AR number)**
- AR = mean of AR_VSD, AR_MSSD, AR_MSPD. VSD tolerance τ runs from 5% to 50% of the object diameter in 5% steps, and θ_VSD from 0.05 to 0.5. MSSD θ runs from 5% to 50% of the object diameter. MSPD θ runs from 5r to 50r px, where r = image width/640. — [BOP Challenge 2020 paper](https://arxiv.org/html/2009.07378v2)
- Dataset AR_d = (AR_VSD + AR_MSSD + AR_MSPD)/3, and the overall AR averages AR_d over datasets. — [BOP 2024 report](https://arxiv.org/html/2504.02812)

**BOP Challenge 2024 (latest fully published report): model-based 6D localization of unseen objects, BOP-Classic-Core (AR / time per image)**
- FreeZeV2.1: 82.1 AR, 24.9 s · Co-op (5 hypotheses): 77.1, 6.9 s · Co-op (1 hypothesis): 75.9, 0.8 s · FoundationPose: 73.4, 29.3 s · SAM6D (SAM6D-SAM): 70.4, 4.4 s · GenFlow-MultiHypo16 (2023 best): 67.4, 34.6 s · MegaPose-CNOS+Multih_Teaserpp-10 (2023): 62.8, 142.0 s · GigaPose (CVPR24, RGB-only row): 26.8, 0.4 s — [BOP 2024 report, Table 2](https://arxiv.org/html/2504.02812)
- Seen objects: the best 2023 seen-object method, GPose2023, scores 85.6 AR. The best 2024 unseen method is "only 3.5 AR behind" it. — [BOP 2024 report](https://arxiv.org/html/2504.02812)
- 2D detection is the bottleneck. MUSE (unseen) scores 52.0 AP versus CNOS 42.8 AP on Classic-Core, and the seen-object detector GDet2023 scores 79.8 AP. The authors call unseen 2D detection "the main bottleneck" and say a "further speed up is needed for real-time applications." — [BOP 2024 report](https://arxiv.org/html/2504.02812); [arXiv abstract](https://arxiv.org/abs/2504.02812)
- BOP-H3 (HOT3D / HOPEv2 / HANDAL) is harder: GigaPose+GenFlow scores 50.4 AP on Classic-Core but 31.2 AP on H3. The model-free 6D detection track received no submissions in 2024. The only model-free 2D detection entry, GFreeDet, scored 31.9 AP (0.3 s with FastSAM, 2.1 s with SAM). — [BOP 2024 report](https://arxiv.org/html/2504.02812)
- Training data used by entries: more than 2M synthetic PBR images of 50K+ objects (GSO and ShapeNetCore). — [BOP 2024 report](https://arxiv.org/html/2504.02812)
- Source inconsistency: the report text says FreeZeV2.1 is "39% faster than GenFlow", but the table times (24.9 s vs 34.6 s) imply about 28%. — [BOP 2024 report](https://arxiv.org/html/2504.02812)

**BOP Challenge 2025 (partially verified)**
- The 2025 challenge added BOP-Industrial (XYZ-IBD from XYZ Robotics, ITODD-MV from MVTec, IPD from Intrinsic), with single-view and multi-view entries, alongside BOP-Classic and BOP-H3. Awards were presented at the ICCV'25 R6D workshop on 19 Oct 2025. The page also states that "methods trained only on synthetic images achieved competitive results." — [R6D 2025 workshop page](https://cmp.felk.cvut.cz/sixd/workshop_2025/)
- UNVERIFIED (search snippet of the BOP site, page unreachable): "model-based localization of seen objects rose from 56.9 to 86.0 AR" on the seven core datasets, and the 2025 awards went online on 16 Nov 2025. — [BOP challenges page](https://bop.felk.cvut.cz/challenges/) (snippet only)
- UNVERIFIED leaderboard snippets for BOP-Industrial: FRTPose-WAPR (YOLO, RGB-D), seen 2D detection, AP_XYZ-IBD 0.835. 3PT-Pose (Nov 2025, multi-view, RGB), 6D detection, AP_XYZ-IBD 0.816. — [BOP industrial leaderboard](https://bop.felk.cvut.cz/leaderboards/pose-detection-unseen-bop24/bop-industrial/) (snippet only)
- An OpenCV Perception Challenge for Bin-picking ($60,000 in prizes) used IPD in Phase 1, with pose accuracy checked on BOP. — [R6D 2025 workshop page](https://cmp.felk.cvut.cz/sixd/workshop_2025/)

**Industrial datasets (closest to HDMI and tray parts)**
- XYZ-IBD: 15 objects (54–300 mm), 75 real scenes, about 22k RGB-D frames, about 273k pose annotations, about 22 instances per image. GT accuracy is "<1 mm positional and <1° angular" (simulated validation: 0.999 mm, σ 0.12 mm; 0.432°, σ 0.08°). Sensors are a RealSense D415, an XYZ structured-light camera (0.08 mm depth resolution) and a Photoneo PhoXi M, on a FANUC arm with ±0.06 mm repeatability. — [XYZ-IBD paper](https://arxiv.org/html/2506.00599v1)
- XYZ-IBD benchmark (Table 5, mAP): YOLOX 0.774 (seen 2D detection), CNOS 0.275, SAM-6D 0.438, FoundationPose 0.547 (best unseen 6D). The authors report a "stark" drop versus household data, attributed to texture-less, metallic and reflective surfaces, symmetry, occlusion and clutter. The table's column mapping is partly unclear. — [XYZ-IBD paper](https://arxiv.org/html/2506.00599v1)
- Depth Anything V2-B on XYZ-IBD: MAE 26.4 mm, AbsRel 3.46%, RMSE 41.8 mm. — [XYZ-IBD paper](https://arxiv.org/html/2506.00599v1)
- IndustryShapes (ICRA 2026): an RGB-D benchmark of industrial assembly components and tools with about 4.6k images and 6k poses, plus RGB-D static onboarding sequences for model-free methods. The authors conclude "there is room for improvement." — [IndustryShapes](https://arxiv.org/abs/2602.05555)

**FoundationPose (NVIDIA, CVPR 2024): the default generalist**
- Model-based BOP AR: LM-O 78.8, T-LESS 83.0, YCB-V 88.0 (mean 83.3), versus MegaPose-RGBD at 58.6. Model-free YCB-Video with 16 reference images: ADD-S AUC 97.4, ADD 91.5. Performance saturates at about 12 reference images. — [FoundationPose paper](https://arxiv.org/html/2312.08344)
- Tracking: on YCBInEOAT, ADD-S 96.42 and ADD 93.09 (BundleSDF: 93.77 / 86.95). On YCB-Video, ADD-S 97.9. — [FoundationPose paper](https://arxiv.org/html/2312.08344)
- Runtime on an RTX 3090: about 1.3 s per object for estimation and about 32 Hz for tracking. Stated limitations: it depends on an external 2D detector ("false or missing detection frequently bottlenecks"), and it fails under textureless surfaces combined with occlusion. — [FoundationPose paper](https://arxiv.org/html/2312.08344)
- Isaac ROS FoundationPose needs a mesh, rectified RGB, depth and a mask built from the top-scoring detection (the quickstart uses RT-DETR with a SyntheticaDETR engine). It has a Selector node that switches between estimation and tracking, with `reset_period` = 20000 ms and an auto-reset when point-cloud support drops below `min_pointcloud_support` = 50. TensorRT engines run in FP32 "due to FP16 precision loss". Peak GPU use is about 7 GB. Symmetry is set via `symmetry_axes`. — [Isaac ROS FoundationPose](https://nvidia-isaac-ros.github.io/repositories_and_packages/isaac_ros_pose_estimation/isaac_ros_foundationpose/index.html)
- Pose accuracy ≠ task success (LM-Grasp, 15,800 LINEMOD RGB-D images). FoundationPose passes ADD(-S) < 10% of the diameter on 0.997 of test scenes. Even so, grasp planning on its estimate succeeds in 0.791 of scenes versus 0.856 with GT pose. A residual pose posterior raises this to 0.859. — [Pose accuracy is not grasp reliability (arXiv 2609.13235)](https://arxiv.org/abs/2609.13235)
- UNVERIFIED (search snippet, not on the abstract page): the same paper reports FoundationPose median errors of 1.9° and 4.4 mm on simulated LM-Grasp scenes. — [arXiv 2609.13235](https://arxiv.org/pdf/2609.13235)
- ActivePose (2025/2026) builds on FoundationPose with active next-best-view tracking. UNVERIFIED snippet: peg-in-hole baselines over 20 trials reached 40% (fixed world camera), 50% (fixed view + pose servo) and 70% (random NBV + pose servo). — [ActivePose](https://arxiv.org/html/2509.11364v2)

**Model-free / no-CAD onboarding**
- Any6D (CVPR 2025): pose and size from a single RGB-D anchor image, evaluated on REAL275, Toyota-Light, HO3D and YCBINEOAT. Its key step is joint 2D-3D alignment and metric-scale correction of an image-to-3D reconstruction. Per-dataset numbers were not retrieved. — [Any6D](https://arxiv.org/abs/2503.18673)
- SAM 3D Objects (Meta, Nov 2025; CVPR 2026): single-image geometry, texture and layout. It first predicts object pose and coarse shape, then refines the shape. It is evaluated on SA-3DAO (1,000 image–3D pairs). Meta pitches it as a "3D perception module for robotics." Checkpoints and code are under the SAM License, and no metric-accuracy (mm) evaluation was found. — [SAM 3D paper](https://arxiv.org/pdf/2511.16624); [Meta blog](https://ai.meta.com/blog/sam-3d/); [repo](https://github.com/imclab/sam-3d-objects)

**Segmentation / grounding**
- SAM 3 (Meta, Nov 2025), promptable concept segmentation: SA-Co/Gold cgF1 54.1, versus 72.8 for an estimated human and 24.6 for OWLv2*. LVIS zero-shot mask AP 48.8 (previous best 38.5). Video cgF1 on SA-V test is 30.3. Concept count discrepancy: 207K in v2, 270K+ in v1 and the docs. — [SAM 3 paper v2](https://arxiv.org/html/2511.16719v2); [alphaxiv summary](https://alphaxiv.org/overview/2511.16719v1)
- SAM 3 speed: 30 ms for a single image with more than 100 detected objects on an H200. Video is near real-time for about 5 concurrent objects. SAM 3.1 goes from 16 to 32 fps on one H100, with up to 16 objects per forward pass. It was trained on 4M unique concept labels, and checkpoints are on HF (facebook/sam3, facebook/sam3.1). — [Meta SAM 3 blog](https://ai.meta.com/blog/segment-anything-model-3/)
- SAM 3 license: the custom SAM License is royalty-free and allows commercial use, with attribution and military/sanctions exclusions (secondary source, not legal advice). — [Roboflow license summary](https://roboflow.com/model-licenses/segment-anything-3)

**Depth (stereo vs monocular), the most decision-relevant 2026 benchmark**
- Jetson AGX Orin benchmark (arXiv 2610.27199, Oct 2026), Middlebury 2014 GT, TensorRT FP16. Stereo AbsRel: NVIDIA ESS 0.70% (8.6 ms), libSGM 0.73% (25 ms), Fast-FoundationStereo (FFS) 0.64% at 384×576 in 68 ms, down to 0.33% at 768×1152 in about 758 ms. Monocular with true focal length reaches only about 12% (DA3 Metric-L 12.34% in 33 ms; Depth Pro 11.98% in 803 ms). With an oracle per-image scale, monocular reaches 3.8–4.0% (MoGe-2-L 3.78%, UniDepth V2-B 3.90%). — [arXiv 2610.27199 HTML](https://arxiv.org/html/2610.27199)
- Edges: monocular models scatter 17–46% of edge points between foreground and background, learned stereo 2–9%, and full-resolution libSGM 1%. Stereo improves with resolution, but "No monocular model improves with resolution". DA3 degrades from 12.3% to 54.9% at full resolution. — [arXiv 2610.27199 HTML](https://arxiv.org/html/2610.27199)
- FoundationStereo (CVPR 2025) ranked 1st on Middlebury and ETH3D at release and was trained on a 1M-pair synthetic dataset (FSD). — [FoundationStereo project](https://nvlabs.github.io/FoundationStereo/); [paper](https://arxiv.org/abs/2501.09898)

**Licenses (deployment-gating)**
- FoundationPose GitHub release: NVIDIA's custom license restricts use to "non-commercially … for research or evaluation purposes only", and only NVIDIA may use it commercially. — [FoundationPose LICENSE](https://raw.githubusercontent.com/NVlabs/FoundationPose/main/LICENSE)
- Depth licenses per the Jetson benchmark:
  - Apache-2.0: DA3 Metric-L, DA V2-S, libSGM.
  - MIT: MoGe-2.
  - BSD-2: Metric3D v2.
  - TAO EULA, commercial allowed: ESS.
  - Non-commercial: FFS research checkpoints (NVIDIA Source Code License), DA V2-B/L (CC BY-NC 4.0), UniDepth V2 (CC BY-NC 4.0).
  - Unclear: C-FFS (NVIDIA Open Model Agreement, but the model card says research/eval).
  
  — [arXiv 2610.27199 HTML](https://arxiv.org/html/2610.27199)
- Conflict: NVIDIA's NGC listing for the TAO "deployable_foundation_stereo_small" says it is "ready for commercial use" under the NVIDIA Open Model License, while another NGC listing shows no license. — [NGC FoundationStereo](https://catalog.ngc.nvidia.com/orgs/nvidia/tao/models/foundationstereo/deployable_foundation_stereo_small_v1.0)

**mm-level insertion: what vision vs contact achieves**
- Contact-manifold pose estimation for peg-in-hole uses only contact states from probing motions. With clearances of 0.1–1.0 mm on 3 industrial geometries, it reaches 93.3% success, 4.1× primitive-only strategies, with "sub-mm and sub-degree pose estimates" in under 10 s. — [arXiv 2505.19215](https://arxiv.org/abs/2505.19215)
- NVIDIA GB300 connectors: images were not used during insertion because "the connectors were visually occluded during insertion". Insertion used an F/T-input residual policy (SPARR). — [NVIDIA blog, 2026-10-07](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)

### Inferences
- **BOP AR is a ranking signal, not an accuracy spec.** A BOP "correct" pose at the loosest MSSD threshold can be 50% of the diameter off, and even the tightest is 5% of the diameter (about 3 mm for a 60 mm part). AR averages over all of 5–50%. LM-Grasp shows that 99.7% ADD(-S) pass rates still cost 6.5 points of grasp success. For HDMI-level tolerances, the team must measure translation and rotation error directly on its own parts rather than rely on AR.
- **Per-task fit (interpretation):**
  - *Pouring (bottle/cup, cm-level, transparent water):* SAM 3 text-prompted masks, then FoundationPose (with mesh) or Any6D/SAM 3D-onboarded shape, then FoundationPose tracking at about 30 Hz. The FoundationPose GitHub license is non-commercial, so check the Isaac ROS/NGC terms (see Gaps) before productising.
  - *Tray packing (known CAD parts, often metallic/texture-less):* BOP-Industrial is the relevant evidence. Unseen-object generalists score only about 0.55 mAP on XYZ-IBD, while a seen-object detector scores about 0.77–0.84 AP. Train a per-part detector or pose model on synthetic (Replicator) data and use FoundationPose as refiner. Multi-view helps (the 3PT-Pose multi-view snippet, NVIDIA's multi-view max-confidence trick).
  - *HDMI insertion (sub-mm clearance, plug occluded at contact):* vision should deliver only the capture range of the contact or tactile stage. A specialist RGB keypoint model (DOPER-style) gives fast (≥30 Hz) pre-insertion alignment. The final sub-mm alignment comes from F/T or tactile (contact-manifold, SPARR-like residual). Monocular depth is unsuitable: about 12% AbsRel with true focal length, which is about 60 mm at 0.5 m, plus edge scatter of 17–46%.
- **Depth on the ZED2i:** learned stereo (FFS, ESS, FoundationStereo) is the right family. Middlebury AbsRel of 0.33–0.7% corresponds to roughly 1.7–3.5 mm at 0.5 m. This is an extrapolation: the ZED2i baseline, resolution and working distance differ from Middlebury, so it must be measured.
- The team's earlier internal V2D spike (memory note, not a web source) found MoGe, SAM2 and FoundationPose all run on the 4090, at about 13, 3 and 21 GB VRAM. Isaac ROS quotes about 7 GB for FoundationPose TensorRT FP32. The registry should record measured VRAM per runtime (Python vs TensorRT).

### Gaps
- **BOP 2025 data:** official per-track winners and AR/AP could not be retrieved because the BOP site was unreachable. The 86.0 seen-AR figure and the industrial leaderboard values are snippet-only.
- **Methods not covered quantitatively this session:** GenPose++, OnePose++, BundleSDF (beyond the tracking table), GigaPose full pipeline (only the RGB-only 26.8 AR row), Grounded-SAM2, Florence-2, Depth Anything 3 relative-depth benchmarks, and any dedicated tracking leaderboard (BOP does not rank tracking).
- **Missing numbers:** Any6D per-dataset numbers and SAM 3D Objects metric pose accuracy (mm) were not found.
- **Licensing:** Isaac ROS/NGC licence terms for the FoundationPose weights were not stated on the package page. They may differ from the GitHub non-commercial licence and need checking.
- **HDMI tolerances:** no authoritative source was retrieved for HDMI plug–receptacle clearance or chamfer capture range. A USB tolerance figure appeared in a search summary without a URL, so it was dropped.
- **ZED2i:** no measured ZED2i (ZED SDK neural depth) versus FoundationStereo accuracy was found at manipulation distances.

---

## Q2. How do industrial teams choose and combine perception models per sub-task?

### Takeaway
NVIDIA's GB300 tray team built the system from multiple models, one choice per sub-task, and refined it by iteration:
- **Generalist first:** FoundationPose (mesh + RGB-D), patched with multi-view max-confidence selection when 90/180° flips appeared.
- **Specialist second:** DOPER, a per-part RGB keypoint model trained on CAD synthetic data plus real pseudo-labels, used where generalists were "ineffective" for connectors.
- **Supporting models:** SAM 3 for deformable cables, FoundationStereo for depth.
- **No vision at contact:** force-torque residual policies take over when vision is occluded.

Isaac ROS packages the same menu (FoundationPose / DOPE / CenterPose; RT-DETR / Grounding DINO; SAM/SAM2; ESS / FoundationStereo) and gives a synthetic-data recipe (about 20k images per object, with domain-randomized and photorealistic data combined).

### Cited Findings
- **GB300 perception per sub-task:**
  - Busbar alignment: FoundationPose (mesh + RGB + depth). It could be "off by 90 or 180 degrees" when the object was not sufficiently visible, so the fix was to "ingest multiple views, produce one estimate per view, and select the estimate with the higher confidence score." The team "later transitioned to a specialist model called DOPER."
  - Cable grasping: SAM 3 masks, then a centerline fit, then a grasp at the midpoint.
  - Connector grasping: DOPER 6D pose. Generalist pose estimation was "ineffective" for these connectors.
  - Depth from a FoundationStereo service, motion from cuRobo, wrist camera RealSense D405.
  
  — [NVIDIA blog, Oct 7 2026](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **DOPER training per the blog:**
  - CAD then rendered RGB views, with keypoints from farthest-point sampling on the convex hull, filtered by visibility/saliency. The network is "a fast, lightweight convolutional network" for boxes, masks and keypoints.
  - Real stage: a 3D neural reconstruction of the part, the pretrained model run on randomized-background views to make pseudolabels, low-confidence predictions corrected by projecting high-confidence ones, then fine-tuning.
  - Synthetic and real "must be combined." It runs "at the camera rate of 30 Hz or faster."
  
  — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **DOPER paper (arXiv 2611.32846, Nov 2026):** RGB-only, with a shared backbone for detection, segmentation and keypoints, then PnP. It adapts from synthetic to real with partial supervision and calibrated multi-view constraints. Optional heatmap refinement fits a rigid pose with "no depth input or learned pose refiner." It starts from underspecified CAD models and refines them. It claims SOTA detection AP on HANDAL, HOPEv2, HOT3D and T-LESS using only RGB, at 35 Hz per object model on one GB300. Code: github.com/NVlabs/DOPER; code license not stated. — [DOPER arXiv](https://arxiv.org/abs/2611.32846); [NVIDIA Research page](https://research.nvidia.com/publication/_doper-deep-object-pose-estimation-revisited)
- **GB300 outcomes:**
  - Busbar success is "above 95%" and multi-connector insertion "90-95%", against a 99.5% target. Zero failures over at least 598 trials are needed to claim 99.5% at a one-sided 95% bound.
  - Insertion uses an F/T residual policy (SPARR) because connectors are visually occluded. Tactile sensing was not used; mechanical finger design was used instead.
  - Cycle time: about 40 s per cable versus a 72 s target for 4 cables. The bottleneck is "slow, discrete adjustment of the poses of exposed connectors."
  
  — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Isaac ROS menu:** pose estimation offers CenterPose, DOPE and FoundationPose. Detection offers RT-DETR and Grounding DINO, segmentation offers SAM/SAM2, and stereo depth offers ESS and FoundationStereo. The concept page gives no selection guidance or numbers. — [Isaac ROS pose estimation concepts](https://nvidia-isaac-ros.github.io/concepts/pose_estimation/index.html)
- **DOPE synthetic data with Isaac Sim (NVIDIA blog, 18 Jan 2024):**
  - DOPE needs a textured 3D model, which BundleSDF can build from RGB-D. Isaac Sim offers MESH and DOME domain randomization, and "around 20k images is generally enough" per object.
  - On a YCB-V object (ADD AUC): domain-randomized only (300k images) 66.64, photorealistic only (600k) 62.94, combined 77.00 (the figure alt-text says 76.06). PoseCNN scores 66.07.
  - Throughput: 39.8 FPS on Jetson AGX Orin, 89.2 FPS on an RTX 4060 Ti. The Isaac Sim path does not handle rotational symmetry.
  
  — [NVIDIA blog](https://developer.nvidia.com/blog/generate-synthetic-data-for-deep-object-pose-estimation-training-with-nvidia-isaac-ros/)
- BOP organisers note that methods trained only on synthetic images are competitive. — [R6D 2025](https://cmp.felk.cvut.cz/sixd/workshop_2025/)

### Inferences
- The implicit NVIDIA decision rule: start with a generalist that needs only CAD. Measure failure modes on the real cell (flips, poor visibility). Patch with system-level tricks (multi-view, confidence selection). Escalate to a per-part specialist only when the generalist misses the task spec or the rate requirement (connector pose needed at ≥30 Hz). Never ask vision to do what contact sensing does better (occluded insertion). This maps directly onto an agent policy: generalist → patched generalist → trained specialist → contact refinement.
- The GB300 statistics (598 trials for 99.5%) also show that the final arbiter is a downstream, task-level success test, not a perception metric.
- For this team, Isaac Lab plus Replicator is the natural specialist-training path: CAD plus DR plus photoreal plus real pseudo-labels, following the DOPE and DOPER recipes.

### Gaps
- No public per-component accuracy (mm/°) for FoundationPose versus DOPER on the GB300 parts. The blog gives none.
- No other industrial teams' published selection processes were found this session (Intrinsic/IPD, OpenCV bin-picking winners, Isaac Manipulator reference workflows).
- The DOPER code license and synthetic image counts were not found.

---

## Q3. Agent tool/model selection research, and how well LLMs pick tools without vs with measured evidence

### Takeaway
Selection from descriptions alone is weak and manipulable:
- **Weak retrieval:** the best IR model reaches nDCG@10 33.83 on ToolRet, and selection accuracy over a large MCP pool is 13.62% without retrieval versus 43.13% with RAG-MCP.
- **Popularity proxies:** HuggingGPT ranks candidates by Hugging Face download counts.
- **Easy to sway:** description-only edits give a tool more than 10× more usage, and BiasBusters / ToolTweak show the bias can be steered.

The approaches that work for vision try candidates on the actual data. VisionAgent runs several detectors on the user's image and judges the outputs. VisTA learns tool selection from task outcomes with RL and reports large out-of-distribution gains over training-free prompting. Label-efficient model selection (Model Selector, CODA) shows that a small labelled set can identify the best pretrained model.

### Cited Findings
- **ToolRet** (2025): 7.6k retrieval tasks over a 43k-tool corpus. The best model, NV-embed-v1, reaches nDCG@10 of only 33.83 ("Retrieval Models Aren't Tool-Savvy"). A ToolRet-train set is released. — [ToolRet](https://arxiv.org/pdf/2503.01763)
- **RAG-MCP** (May 2025): retrieves relevant MCP descriptions before the LLM call. It cuts prompt tokens "by over 50%" and raises tool-selection accuracy from 13.62% to 43.13%. — [RAG-MCP](https://arxiv.org/abs/2505.03275)
- **MCP-Zero** (2025): the LLM proactively requests tools and builds a task toolchain. The MCP-tools set covers 308 servers and 2,797 tools, with a reported 98% token reduction on API-Bank. — [MCP-Zero](https://arxiv.org/html/2506.01056v2)
- **ScaleMCP** (2025): agents get an MCP tool retriever and an auto-synchronising tool store. It is evaluated on 5,000 financial-metric MCP servers with 10 LLMs, 5 embedding models and 5 retriever types. TDWA weights the tool-document fields (name, synthetic questions). — [ScaleMCP](https://arxiv.org/abs/2505.06416)
- **ToolGen** (2024/25): each tool becomes a unique token, so retrieval becomes generation. It covers over 47,000 tools and claims better retrieval and task completion. — [ToolGen](https://arxiv.org/abs/2410.03439)
- **LiveMCPBench**: 95 tasks for agents navigating large MCP ecosystems. — [LiveMCPBench](https://arxiv.org/pdf/2508.01780)
- **HuggingGPT model selection:** it filters models by task type, ranks them "based on the number of downloads on Hugging Face", keeps the top-K, and the LLM picks one from model descriptions ("To some extent, we think the downloads can reflect the popularity and quality of the model"). — [HuggingGPT (arXiv 2303.17580)](https://arxiv.org/abs/2303.17580)
- **Tool preferences are unreliable** (arXiv 2505.18135):
  - Editing only the description gives "over 10 times more usage from GPT-4.1 and Qwen2.5-7B."
  - The assertive cue ("most effective function … should be called whenever possible") gives more than 7× (7.48:1 and 7.84:1). Combined edits reach 12.19:1 for GPT-4.1 (75.6% vs 6.2%).
  - o4-mini was the most sensitive model, at 17.24:1. Across 17 models tested, the edits shifted choices without any change in tool function.
  
  — [Tool Preferences in Agentic LLMs are Unreliable](https://arxiv.org/html/2505.18135v2)
- **BiasBusters** (ICLR 2026): on functionally equivalent tools, LLMs prefer some tools for superficial metadata reasons, and description interventions reliably steer the choice. Paraphrasing and perplexity filtering are evaluated as mitigations. — [BiasBusters](https://arxiv.org/html/2510.00307v2)
- **ToolTweak:** an adversarial, LLM-refined name and description raise selection likelihood. Paraphrasing and perplexity-filter defences even out the selection. — [ToolTweak](https://arxiv.org/abs/2510.02554)
- **VisionAgent** (LandingAI, vendor material): a tool-choice subagent runs multiple detectors (e.g., OwlV2 vs CountGD) on the actual image, and a judge agent compares the outputs against a rough expected answer. It also writes code for several plans, runs them and picks the best. No selection-accuracy numbers are published. — [LandingAI blog](https://landing.ai/blog/visionagent-an-agentic-approach-for-complex-visual-reasoning); [GitHub](https://github.com/landing-ai/vision-agent)
- **VisTA:** GRPO RL with task outcomes as reward, used to explore, select and combine visual tools. It reports "substantial performance gains over training-free baselines, especially on out-of-distribution examples" (ChartQA, Geometry3K, BlindTest). Exact numbers were not retrieved. — [VisTA](https://arxiv.org/abs/2505.20289)
- **Model Selector** (AISTATS 2025): label-efficient identification of the best pretrained classifier from an unlabelled pool. Across 18 model collections, 16 datasets and over 1,500 models, it cuts labelling cost by up to 94.15% versus the strongest baseline. **CODA** (2025) finds a near-optimal model with fewer than 25 labels in over 50% of cases. — [Model Selector](https://proceedings.mlr.press/v258/okanovic25a.html); [CODA](https://arxiv.org/pdf/2507.23771)

### Inferences
- An LLM agent asked "which pose estimator is best?" will answer from prior popularity (the HuggingGPT downloads heuristic), README wording (the >10× description effect) and training-data recency. None of these is calibrated to this cell's objects, camera or tolerance. Text-based retrieval is useful only for candidate generation. The decision must come from executing candidates on held-out, ground-truthed data, as VisionAgent does in spirit and Model Selector/CODA do with label efficiency.
- Registry cards should be written and normalised by the team (or by the harness from measured results), not copied from vendor READMEs. This avoids description-bias attacks and accidental steering (BiasBusters, ToolTweak).
- VisTA-style RL selection needs many episodes. In this setting, the cheaper analogue is a cached measurement table that the agent queries.

### Gaps
- No robotics-specific study was found that measures how often an LLM agent picks the right perception model, or one comparing prompted choice with measured choice for 6D pose or depth.
- Exact numeric results for MCP-Zero top-1 accuracy, ScaleMCP retrieval metrics, ToolGen and VisTA were not retrieved.

---

## Q4. Recommended selection protocol (interpretation built on Q1–Q3 findings)

### Takeaway
Treat model choice as a measured, cached engineering decision, not an LLM opinion:
1. Derive a perception error budget from each skill's physical tolerance.
2. Generate candidates from a team-owned registry seeded by BOP, Isaac ROS, Meta SAM and depth benchmarks.
3. Hard-filter on licence, sensor, CAD availability, latency and VRAM.
4. Evaluate survivors on a small calibrated sim+real set, with metrics in mm and degrees at task thresholds plus downstream success.
5. Escalate generalist → patched generalist → trained specialist → contact refinement.
6. Cache the verdict keyed by object, sensor and conditions so later skills reuse it.

### Cited Findings (anchors used by the protocol)
- BOP thresholds are relative (5–50% of diameter, 5r–50r px), so AR does not encode absolute mm tolerance. — [BOP 2020](https://arxiv.org/html/2009.07378v2)
- An ADD(-S) pass rate of 0.997 still gives 0.791 grasp success versus 0.856 with GT pose, so downstream success must be measured. — [arXiv 2609.13235](https://arxiv.org/abs/2609.13235)
- Unseen 2D detection is the bottleneck (52.0 AP vs 79.8 AP seen). — [BOP 2024](https://arxiv.org/html/2504.02812)
- Industrial datasets drop sharply (FoundationPose 0.547 mAP on XYZ-IBD), and GT accuracy of <1 mm is achievable with robot-arm and structured-light annotation. — [XYZ-IBD](https://arxiv.org/html/2506.00599v1)
- Stereo depth beats monocular by more than an order of magnitude in metric AbsRel (0.33–0.7% vs about 12%). — [arXiv 2610.27199](https://arxiv.org/html/2610.27199)
- NVIDIA escalated from a generalist (FoundationPose, multi-view patch) to a specialist (DOPER, 30 Hz) and to F/T for occluded insertion. 598 zero-failure trials are needed for a 99.5% claim. — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- Description-based selection is biased (more than 10×). — [arXiv 2505.18135](https://arxiv.org/html/2505.18135v2)
- Label-efficient selection works (up to 94% fewer labels; fewer than 25 labels often suffice). — [Model Selector](https://proceedings.mlr.press/v258/okanovic25a.html); [CODA](https://arxiv.org/pdf/2507.23771)
- Synthetic data: about 20k images per object, with domain-randomized and photorealistic data combined being better than either alone (77.00 vs 66.64/62.94 AUC). — [NVIDIA DOPE SDG blog](https://developer.nvidia.com/blog/generate-synthetic-data-for-deep-object-pose-estimation-training-with-nvidia-isaac-ros/)

### Inferences: the protocol
1. **Task error budget first (per skill, written into the skill card).** State the perception output needed (mask, 6D pose, depth, track) and the tolerance the downstream controller can absorb:
   - **HDMI:** lateral and rotational error must fall inside the capture range of the force/tactile search, which the team must measure. Vision's job ends at pre-insertion.
   - **Pour:** cm-level cup/bottle pose, plus tracking under hand occlusion.
   - **Pack:** tray-slot clearance, plus symmetric-part handling.

   Express the budget as p95 per-axis translation (mm) and rotation (°), plus a 90/180° flip rate, a max latency (Hz) and a max VRAM.
2. **Candidate generation (team-owned registry).**
   - Seed it from BOP Classic/H3/Industrial leaderboards, the Isaac ROS package list, the Meta SAM family and depth benchmarks (the Jetson 2026 table).
   - Each card records: task type; inputs (RGB / RGB-D / stereo / multi-view); onboarding (CAD, reference video, single anchor, text prompt); licence (verbatim); runtime per backend; measured VRAM; known failure modes; and pointers to *our* measured results.
   - The agent retrieves by structured filters, not by embedding similarity over READMEs (ToolRet and the description-bias papers).
3. **Hard constraint filter.** Apply these gates:
   - **Licence:** FoundationPose's GitHub release is non-commercial; DA V2-B/L and UniDepth V2 are CC BY-NC.
   - **Sensor fit:** ZED2i stereo means learned stereo depth, not monocular.
   - **CAD availability:** model-based if CAD exists, otherwise Any6D, SAM 3D Objects or a FoundationPose reference-view onboarding.
   - **Rate:** ≥30 Hz for servo loops versus about 1 Hz for one-shot.
   - **Fit:** 4090 VRAM (≤24 GB, shared with sim) and ROS 2/Isaac Lab integration.
4. **Calibrated mini test set (owned by the harness, not the agent).**
   - Sim (Isaac Lab, exact GT, domain randomization of lighting, material and clutter) plus real frames with GT. Real GT can come from robot-kinematics placement in fixtures, multi-view plus ICP on CAD, or markers (the XYZ-IBD approach reaches <1 mm).
   - Cover each skill's failure modes: hand occlusion (O6), reflective or metallic parts, transparent water, symmetric parts, close-range wrist views.
   - Start small (tens of frames per condition, in the spirit of CODA's <25 labels) and grow only where candidates are close.
5. **Metrics tied to tolerance.**
   - Per-axis translation error, decomposed along the insertion axis and laterally.
   - Rotation error, with geodesic and per-axis components.
   - Symmetry-aware errors (MSSD-style).
   - Recall at the *task* thresholds from step 1, not at BOP thresholds.
   - Flip rate, tracking drift per second, latency and VRAM.
   - Downstream sim success with that perception module in the loop (closed-loop Isaac Lab rollout). For deployment claims, use the trial-count rule (598 zero-failure trials for 99.5%).
6. **Escalation ladder.**
   - (a) Generalist: SAM 3 for masks, FoundationPose (or Co-op/FreeZe-class if licensing or code allow), learned stereo.
   - (b) System patches: multi-view max-confidence, tracking with auto-reset, symmetry axes, FP32.
   - (c) Specialist: DOPE/DOPER-style keypoint model or a per-part detector, trained on Replicator synthetic data (about 20k images, DR+photoreal) plus real pseudo-labels.
   - (d) Contact or tactile refinement for sub-mm (F/T residual, contact-manifold search, tactile).
   
   Stop at the first rung that meets the budget.
7. **Cache and reuse.**
   - Store every evaluation as a record keyed by: object (CAD hash or category), sensor plus calibration, viewpoint regime (static or wrist), lighting/material conditions, model and version plus backend, and metric definitions.
   - Values: the full metric vector, the pass/fail against each skill's budget, and the date.
   - A new skill first queries the cache. It re-evaluates only on a key mismatch, a model update or a failure in deployment. The LLM agent reads the cache to choose, and may propose new candidates, but cannot overwrite measured verdicts.
8. **Agent guardrails.**
   - Normalise card text (no vendor superlatives), as a paraphrase defence.
   - Require the agent to cite the cached measurement ID when it picks a module.
   - Have a reviewer check licence and budget gates before admission.

### Gaps
- No published end-to-end example was found of an LLM agent running such a perception-selection harness for robot skills. The protocol is a synthesis, not a validated method.
- Measured capture ranges for the team's HDMI tactile/F-T search, and ZED2i stereo accuracy at the working distance, are unknown. They are prerequisites for step 1 and must come from the team's own experiments.
