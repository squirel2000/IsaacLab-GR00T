"""FluxVLA DiT4DiT pour-water v2: v1 + train-only image aug + train-only state dropout, 20K schedule.

Copy of dit4dit_openarm_o6_pourwater.py (v1, kept untouched for reproducibility). Why: v1 scores
0% closed-loop -- the DiT-B head overfits the scripted demos and the grasp trigger depends on
exact wrist_L imagery -- and the left-hand phase is best at 10K-20K steps.

Deltas vs v1 (everything else -- model, warm start, LRs, head dropout 0.2, bs4 + grad-ckpt,
statistics, the whole inference side -- is identical, and test_dit4dit_v2_config.py pins that):

* schedule: max_steps 20000 (env FLUXVLA_OPENARM_MAX_STEPS, default 20000), warmup 1000,
  save every 2000, keep the last 5.
* ``AugVideo`` (train only): crop_scale=(0.9, 1.0), brightness/contrast/saturation (0.8, 1.2),
  hue_delta=0.05, prob=1.0. It runs after NormalizeImages (float32 [0, 1], flattened CHW, which
  AugVideo accepts and ColorJitter needs) and before PrepareVideo; it applies ONE crop and ONE
  jitter to all 27 frames, so every frame and view of a sample shares them.
* ``StateDropout`` (overlay fluxvla_ext/state_dropout.py, train only): prob 0.2, zeroes the
  WHOLE 64-D ``states`` vector right after SinCosKeys (never the raw angles: sin(0)=0 / cos(0)=1
  is a real pose).
"""

# Standalone config (no parent), but the `_base_` assignment must exist: mmengine's
# Config._is_lazy_import() ast-walks the WHOLE file (nested function bodies included) and only a
# top-level `_base_` assignment short-circuits it. Without it, the helpers' nested `import os/json`
# (judged non-builtin under uv-managed Python on Pegasus) and `with open(...)` (a parse error:
# "Only `read_base` context manager ...") would break parsing.
_base_ = []


# No top-level `import`: mmengine flips a config into lazy-import mode when it sees an import it
# judges non-builtin, and under a uv-managed Python (Pegasus) even json/os are judged non-builtin.
def _env(name, default):
    import os
    return os.environ.get(name, default)


def _load_json(path):
    import json
    with open(path, 'r') as f:
        return json.load(f)


def _register_overlay_transforms(overlay_root):
    """Import fluxvla_ext so its classes land in FluxVLA's TRANSFORMS and VLM_BACKBONES registries.

    Runs whenever this config is parsed (train.py and serve.py both parse it), before any model
    or transform is built; dataloader workers are forked afterwards and inherit it. The overlay
    root is APPENDED to sys.path (see gr00tn17_openarm_o6_pourwater.py).
    """
    import importlib
    import os
    import sys
    overlay_root = os.path.normpath(overlay_root)
    if overlay_root not in sys.path:
        sys.path.append(overlay_root)
    importlib.import_module('fluxvla_ext.no_letterbox')
    importlib.import_module('fluxvla_ext.dit4dit_prompt_cache')
    importlib.import_module('fluxvla_ext.state_dropout')
    return overlay_root


_OVERLAY_ROOT = _register_overlay_transforms('{{ fileDirname }}/..')

_DATASET_ROOT = _env(
    'FLUXVLA_OPENARM_DATASET',
    '/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21')
_MAX_STEPS = int(_env('FLUXVLA_OPENARM_MAX_STEPS', '20000'))
_DIT4DIT_INIT = _env(
    'FLUXVLA_DIT4DIT_INIT',
    './checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/'
    'step-200000-epoch-01-loss=0.0678.safetensors')
_COSMOS = _env('FLUXVLA_COSMOS_BASE', './checkpoints/Cosmos-Predict2.5-2B')
_BATCH_SIZE = int(_env('FLUXVLA_DIT4DIT_BS', '4'))                       # bs4 fits only with grad-ckpt (1xH100 80 GB)
_GRAD_CKPT = _env('FLUXVLA_DIT4DIT_GRAD_CKPT', '1') == '1'  # bs4 without it OOMs; 2.08 s/step

_cosmos_revision = 'diffusers/base/post-trained'
_cosmos_tokenizer = dict(
    type='PretrainedTokenizer',
    model_path=_COSMOS + '/tokenizer',
    model_max_length=512,
)

_action_dim, _ori_action_dim, _state_dim, _HORIZON = 32, 26, 64, 16
_frame_window_size, _image_frame_stride, _IMG = 9, 2, 224

_STATISTIC_NAME = 'openarm_o6_pourwater'
_EMBODIMENT_KEY = 'openarm_o6'
_MODALITY_KEYS = ['left_arm', 'right_arm', 'left_hand', 'right_hand']
_RELATIVE_GROUPS = ('left_arm', 'right_arm')
_DELTA_MASK = [True] * 14 + [False] * 12
_VIDEO_KEYS = ['camera_head', 'camera_wrist_L', 'camera_wrist_R']
_PARQUET_VIDEO_KEYS = [
    'observation.images.head',
    'observation.images.wrist_L',
    'observation.images.wrist_R',
]
_N17_STATISTICS = _load_json('{{ fileDirname }}/openarm_o6_pourwater_n17_statistics.json')

seed = 42


def _flatten_group_statistics(statistics, groups):
    fields = ('min', 'max', 'mean', 'std', 'q01', 'q99')
    return {field: [v for g in groups for v in statistics[g][field]] for field in fields}


def _build_horizon_action_statistics(statistics, horizon=_HORIZON):
    """Official N1.7 mixed bounds: per-step relative arms, absolute (q01/q99) hands."""
    result = {}
    for field, absolute_field in (('min', 'q01'), ('max', 'q99')):
        rows = []
        for step in range(horizon):
            row = []
            for group in _MODALITY_KEYS:
                if group in _RELATIVE_GROUPS:
                    row.extend(statistics['relative_action'][group][field][step])
                else:
                    row.extend(statistics['action'][group][absolute_field])
            rows.append(row)
        result[field] = rows
    return result


_STATS = _N17_STATISTICS[_EMBODIMENT_KEY]
_DATASET_STATISTICS = {
    _STATISTIC_NAME: {
        # Present for the dataset wrapper / saved statistics; unused (state_norm_type='none').
        'states': _flatten_group_statistics(_STATS['state'], _MODALITY_KEYS),
        'actions': _build_horizon_action_statistics(_STATS, horizon=_HORIZON),
    }
}

model = dict(
    type='DiT4DiTVLA',
    # Warm start: the released RoboCasa DiT4DiT policy, loaded key-for-key (native FluxVLA names).
    name_mapping=None,
    # Strict: a partially matched warm start raises (Missing key(s)) instead of leaving the
    # unmatched transformer/head params on meta, i.e. silently random. The overlay backbone drops
    # exactly its 3 prompt_cache_* buffers (absent from RoboCasa) from the missing list.
    strict_mapping=True,
    pretrained_name_or_path=_DIT4DIT_INIT,
    # Architecture on meta tensors; BaseVLA.from_pretrained then assigns every checkpoint tensor
    # (the checkpoint carries the full Cosmos pipeline, so Cosmos weights are never downloaded).
    init_empty_weights=True,
    # The source trainer repeats each sample four times with independent action noise.
    repeated_diffusion_steps=4,
    vlm_backbone=dict(
        type='Cosmos25BackbonePromptCache',
        base_model=_COSMOS,
        revision=_cosmos_revision,
        torch_dtype='bf16',
        # Only the transformer's params are fp32: RoboCasa stores it F32 and the runner trains
        # it fp32 (pre_fsdp_param_dtype); text encoder / VAE stay bf16 like the checkpoint.
        transformer_torch_dtype='fp32',
        local_files_only=True,
        load_pretrained_weights=False,
        drop_text_encoder=False,
        extract_layer=17,
        trainable=True,
        frozen_submodules=['text_encoder', 'vae'],
        split_future_frames=True,
        num_frames_out=_frame_window_size,
        fixed_seed=None,
        num_inference_steps=1,
        conditional_frame_timestep=0.0001,
        future_loss_type='flow_matching',
        detach_hidden_states=True,
        # Match the released RoboCasa checkpoint rather than the YAML defaults.
        flow_matching_time_distribution='uniform',
        flow_matching_high_sigma_ratio=None,
        flow_matching_high_sigma_min=None,
        fsdp_min_num_params=0,
    ),
    vla_head=dict(
        type='DiT4DiTActionHead',
        action_model_type='DiT-B',
        hidden_size=2560,
        add_pos_embed=True,
        max_seq_len=1024,
        action_dim=_action_dim,
        ori_action_dim=_ori_action_dim,
        state_dim=_state_dim,
        future_action_window_size=_HORIZON - 1,
        action_horizon=_HORIZON,
        noise_beta_alpha=1.5,
        noise_beta_beta=1.0,
        noise_s=0.999,
        num_timestep_buckets=1000,
        num_inference_timesteps=4,
        diffusion_model_cfg=dict(
            cross_attention_dim=2048,
            dropout=0.2,
            final_dropout=True,
            interleave_self_attention=True,
            norm_type='ada_norm',
            num_layers=16,
            output_dim=2560,
            positional_embeddings=None,
        ),
    ),
    freeze_vlm_backbone=False,
)

# Serving restores a complete (slimmed) FluxVLA checkpoint: meta build, no warm start, bf16
# transformer, and no text encoder (the prompt embedding comes from the checkpoint's cache).
inference_model = dict(
    model,
    pretrained_name_or_path=None,
    init_empty_weights=True,
    vlm_backbone=dict(
        model['vlm_backbone'],
        load_pretrained_weights=False,
        drop_text_encoder=True,
        transformer_torch_dtype=None,
    ),
)

# ONE image resize for train and inference (see module docstring): cv2 INTER_AREA on uint8
# pixels, then /255 -> float32 [0, 1]. Output is flattened CHW, [N * 3, 224, 224].
_RESIZE_TRANSFORMS = [
    dict(
        type='ResizeImages',
        height=_IMG,
        width=_IMG,
        backend='cv2',
        interpolation='area',
        output_layout='flattened_chw',
    ),
    dict(
        type='NormalizeImages',
        means=[0.0, 0.0, 0.0],
        stds=[1.0, 1.0, 1.0],
        scale_to_unit_interval=True,
    ),
]

_SINCOS_STATES = dict(
    type='SinCosKeys',
    keys=['states'],
    target_dims={'states': _state_dim},
    interleave=True,
    expand_axis=0,
    # The source StateActionSinCosTransform uses torch.float32 kernels.
    backend='torch',
)

# v2, train only: one crop + color jitter per sample, shared by all 9 frames x 3 views (see the
# module docstring for the input format and placement).
_AUG_VIDEO = dict(
    type='AugVideo',
    crop_scale=(0.9, 1.0),   # 90-100% so full-FOV frames (as at inference) also occur in training
    brightness_range=(0.8, 1.2),
    contrast_range=(0.8, 1.2),
    saturation_range=(0.8, 1.2),
    hue_delta=0.05,
    prob=1.0,
)

# v2, train only: zero the whole 64-D sin/cos state with p=0.2 (after SinCosKeys, never before).
_STATE_DROPOUT = dict(
    type='StateDropout',
    keys=('states', ),
    prob=0.2,
)

_PROCESS_PROMPT = dict(
    type='ProcessCosmos25Prompt',
    tokenizer=_cosmos_tokenizer,
    input_key='task_description',
    remove_input_key=True,
)

_dit4dit_train_transforms = [
    dict(
        type='ProcessParquetInputs',
        parquet_keys=[
            'observation.state',
            'timestamp',
            'actions',
            'info',
            'stats',
            'action_masks',
        ],
        video_keys=_PARQUET_VIDEO_KEYS,
        name_mappings={
            'observation.state': ['states'],
            'actions': ['actions'],
        },
    ),
    # Arms become state-relative; needs the raw joint state, so it runs before sin/cos.
    dict(
        type='RelativeActions',
        mask=_DELTA_MASK,
    ),
    _SINCOS_STATES,
    _STATE_DROPOUT,
    _PROCESS_PROMPT,
    *_RESIZE_TRANSFORMS,
    _AUG_VIDEO,
    # [3 views * 9 frames * 3, 224, 224] -> [3, 9, 224, 672]; per-frame masks combined over views.
    dict(
        type='PrepareVideo',
        num_views=3,
        frame_window_size=_frame_window_size,
        tile_direction='horizontal',
        combine_view_masks=True,
    ),
    dict(
        type='NormalizeStatesAndActions',
        state_key='states',
        action_key='actions',
        state_dim=None,
        action_dim=_action_dim,
        state_norm_type='none',
        normalize_states=False,
        action_norm_type='min_max',
        norm_type='min_max',
        # Same as the RoboCasa template: divide by (max - min) exactly.
        normalization_epsilon=0.0,
        zero_constant_min_max_dims=True,
        clip_norm=True,
        preserve_input_dtype=True,
        valid_action_dim=_ori_action_dim,
        mark_all_action_steps_valid=True,
        output_dtype='float16',
    ),
]

train_dataloader = dict(
    per_device_batch_size=_BATCH_SIZE,
    per_device_num_workers=8,
    dataset=dict(
        type='DistributedRepeatingDataset',
        name_mappings={
            'observation.state': ['states'],
            'action': ['actions'],
        },
        statistic_keys=['observation.state', 'timestamp', 'action'],
        statistic_name=_STATISTIC_NAME,
        dataset_statistics=_DATASET_STATISTICS,
        shuffle=True,
        reshuffle_each_epoch=True,
        seed=seed,
        datasets=[
            dict(
                type='ParquetDataset',
                data_root_path=_DATASET_ROOT,
                statistic_name=_STATISTIC_NAME,
                action_key='action',
                use_delta=False,
                window_start_idx=0,
                # Same split rule as Phase A: first 90% of episodes by episode order.
                train_episode_fraction=0.9,
                repeat_to_full_length=False,
                transforms=_dit4dit_train_transforms,
                action_window_size=_HORIZON,
                frame_window_size=_frame_window_size,
                frame_sample_stride=_image_frame_stride,
                require_full_window=True,
                # RoboCasa template: normalize in the parquet dtype, cast to fp16 at the end.
                action_dtype=None,
            ),
        ],
    ),
)

runner = dict(
    type='FSDPTrainRunner',
    max_epochs=None,
    max_steps=_MAX_STEPS,
    grad_accumulation_steps=1,
    optimizer=dict(
        type='AdamW',
        lr=3e-5,
        weight_decay=1e-8,
        weight_decay_all_params=True,
        eps=1e-8,
        betas=(0.9, 0.95),
        paramwise_learning_rate={
            'vlm_backbone.transformer': 1e-5,
            'vla_head': 1e-4,
        },
    ),
    max_grad_norm=1.0,
    save_iter_interval=2000,   # every 2K: checkpoints are selected by closed-loop evals
    max_keep_ckpts=5,
    collator=dict(
        type='DictCollator',
        keys=[
            'states',
            'timestamp',
            'images',
            'img_masks',
            'actions',
            'action_masks',
            'frame_masks',
            'lang_tokens',
            'lang_masks',
        ],
        meta_keys=['info', 'stats'],
    ),
    tokenizer=_cosmos_tokenizer,
    sampler=None,
    metric=dict(
        type='VLAMetric',
        active_trackers=('jsonl', ),
        run_dir='work_dirs',
        grad_accumulation_steps=1,
        window_size=1,
    ),
    lr_scheduler=dict(
        type='linear-warmup+cosine-decay',
        warmup_steps=1000,      # v2 (v1: 2000; RoboCasa from-Cosmos recipe: 5000)
        min_lr=5e-7,
    ),
    sharding_strategy='no-shard',
    # FP32 master parameters for the trainable transformer + head; the frozen text encoder / VAE
    # are FSDP-ignored and stay bf16.
    pre_fsdp_param_dtype='fp32',
    enable_gradient_checkpointing=_GRAD_CKPT,
    enable_mixed_precision_training=True,
    mixed_precision_dtype='bf16',
    reduce_in_full_precision=False,
    change_key_name=False,
)

# serve.py reads only inference.dataset and inference.denormalize_action (the evalbot adapter owns
# the robot I/O). PrivateInferenceDataset hands over CHW uint8 views, `task_description` and the
# raw 26-D `states` (qpos).
inference = dict(
    dataset=dict(
        type='PrivateInferenceDataset',
        inject_model_path=False,
        statistic_name=_STATISTIC_NAME,
        img_keys=_VIDEO_KEYS,
        transforms=[
            _PROCESS_PROMPT,
            *_RESIZE_TRANSFORMS,
            # [3 views * 3, 224, 224] -> [3, 1, 224, 672]
            dict(
                type='PrepareVideo',
                num_views=3,
                frame_window_size=1,
                tile_direction='horizontal',
            ),
            _SINCOS_STATES,
        ],
    ),
    # min_max matches the training action_norm_type; arms are restored from the raw state.
    denormalize_action=dict(
        type='DenormalizeDeltaAction',
        statistic_name=_STATISTIC_NAME,
        norm_type='min_max',
        action_dim=_ori_action_dim,
        delta_action_mask=_DELTA_MASK,
    ),
)

# Never run FluxVLA's RoboCasa/LIBERO evaluator.
eval = None
