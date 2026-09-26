"""FluxVLA-native GR00T N1.7 on OpenArm + LinkerHand O6 pour-water (framework-parity arm).

Recipe and normalization statistics are copied from the Isaac-GR00T N1.7 baseline
(artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921): stats are that
checkpoint's processor/statistics.json["new_embodiment"], and projector slot 10 is the one
Isaac-GR00T maps new_embodiment to. Structure follows the upstream RoboCasa N1.7 config
(official-recipe port); the inference block follows the upstream dual-Franka config.
"""

_base_ = ['../../FluxVLA/configs/gr00tn17/gr00tn17_qwen3vl_2b_libero_10_full_finetune.py']


# No top-level `import`: mmengine flips a config into lazy-import mode when it sees an
# import it judges non-builtin, and under a uv-managed Python (Pegasus) even json/os are
# judged non-builtin (stdlib lives outside the venv/system prefix). Imports nested in
# functions are only reached after the top-level `_base_` assignment decides the mode.
def _env(name, default):
    import os
    return os.environ.get(name, default)


def _load_json(path):
    import json
    with open(path, 'r') as f:
        return json.load(f)


def _register_overlay_transforms(overlay_root):
    """Import fluxvla_ext so its classes land in FluxVLA's TRANSFORMS and VLAS registries.

    Runs whenever this config is parsed (train.py and serve.py both parse it), before any
    transform or model is built; dataloader workers are forked afterwards and inherit it.
    The overlay root is APPENDED to sys.path: it also holds `tools/` and `tests/` packages,
    which must not shadow same-named packages earlier on the path (only `fluxvla_ext` is
    meant to resolve from here; its module paths stay `fluxvla_ext.*` for pickling).
    """
    import importlib
    import os
    import sys
    overlay_root = os.path.normpath(overlay_root)
    if overlay_root not in sys.path:
        sys.path.append(overlay_root)
    importlib.import_module('fluxvla_ext.no_letterbox')
    importlib.import_module('fluxvla_ext.bf16_frozen_backbone')
    return overlay_root


_OVERLAY_ROOT = _register_overlay_transforms('{{ fileDirname }}/..')

_DATASET_ROOT = _env(
    'FLUXVLA_OPENARM_DATASET',
    '/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21')
_MAX_STEPS = int(_env('FLUXVLA_OPENARM_MAX_STEPS', '150000'))   # = baseline (user decision 2026-09-25)
_STATISTIC_NAME = 'openarm_o6_pourwater'
_EMBODIMENT_KEY = 'openarm_o6'
_EMBODIMENT_ID = 10
_N17_INIT_CKPT = './checkpoints/GR00T-N1.7-3B'
_QWEN_TOKENIZER_PATH = 'fluxvla/models/third_party_models/qwen3_tokenizer'
_HORIZON = 40
_TASK_DESCRIPTION = 'take the mug on the mug mat, and pour water from the bottle into the mug.'
_N17_STATISTICS = _load_json('{{ fileDirname }}/openarm_o6_pourwater_n17_statistics.json')

_MODALITY_KEYS = ['left_arm', 'right_arm', 'left_hand', 'right_hand']
_RELATIVE_GROUPS = ('left_arm', 'right_arm')
_DELTA_MASK = [True] * 14 + [False] * 12
_VIDEO_KEYS = ['camera_head', 'camera_wrist_L', 'camera_wrist_R']
_RELATIVE_JOINT_ACTION = dict(rep='RELATIVE', type='NON_EEF', format='DEFAULT', state_key=None)
_ABSOLUTE_JOINT_ACTION = dict(rep='ABSOLUTE', type='NON_EEF', format='DEFAULT', state_key=None)
_N17_MODALITY_CONFIGS = {
    _EMBODIMENT_KEY: dict(
        video=dict(delta_indices=[0], modality_keys=_VIDEO_KEYS),
        state=dict(delta_indices=[0], modality_keys=_MODALITY_KEYS),
        action=dict(
            delta_indices=list(range(_HORIZON)),
            modality_keys=_MODALITY_KEYS,
            action_configs=[_RELATIVE_JOINT_ACTION, _RELATIVE_JOINT_ACTION,
                            _ABSOLUTE_JOINT_ACTION, _ABSOLUTE_JOINT_ACTION]),
        language=dict(delta_indices=[0], modality_keys=['task']),
    ),
}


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
        'states': _flatten_group_statistics(_STATS['state'], _MODALITY_KEYS),
        'actions': _build_horizon_action_statistics(_STATS),
    }
}
# Same as the upstream RoboCasa N1.7 _PROCESSOR_KWARGS except the three embodiment fields.
_PROCESSOR_KWARGS = dict(
    modality_configs=_N17_MODALITY_CONFIGS,
    statistics=_N17_STATISTICS,
    embodiment_id_mapping={_EMBODIMENT_KEY: _EMBODIMENT_ID},
    max_state_dim=132,
    max_action_dim=132,
    max_action_horizon=40,
    use_percentiles=True,
    clip_outliers=True,
    use_relative_action=True,
    apply_sincos_state_encoding=False,
    formalize_language=True,
    use_albumentations=True,
    shortest_image_edge=256,
    crop_fraction=0.95,
    image_target_size=(256, 256),
    image_crop_size=(230, 230),
    state_dropout_prob=0.2,
    color_jitter_params=dict(brightness=0.3, contrast=0.4, saturation=0.5, hue=0.08),
)

# Copied verbatim from the upstream RoboCasa N1.7 config (vlm_backbone references it).
_QWEN3_VL_CONFIG = dict(
    architectures=['Qwen3VLForConditionalGeneration'],
    image_token_id=151655,
    video_token_id=151656,
    vision_start_token_id=151652,
    vision_end_token_id=151653,
    tie_word_embeddings=False,
    text_config=dict(
        model_type='qwen3_vl_text',
        vocab_size=151936,
        hidden_size=2048,
        intermediate_size=6144,
        num_hidden_layers=28,
        num_attention_heads=16,
        num_key_value_heads=8,
        head_dim=128,
        hidden_act='silu',
        max_position_embeddings=262144,
        initializer_range=0.02,
        rms_norm_eps=1e-6,
        use_cache=False,
        attention_bias=False,
        attention_dropout=0.0,
        rope_parameters=dict(
            rope_type='default',
            rope_theta=5000000.0,
            mrope_section=[24, 20, 20],
            mrope_interleaved=True,
        ),
    ),
    vision_config=dict(
        model_type='qwen3_vl_vision',
        depth=24,
        hidden_size=1024,
        hidden_act='gelu_pytorch_tanh',
        intermediate_size=4096,
        num_heads=16,
        in_channels=3,
        patch_size=16,
        spatial_merge_size=2,
        temporal_patch_size=2,
        out_hidden_size=2048,
        num_position_embeddings=2304,
        deepstack_visual_indexes=[5, 11, 17],
        initializer_range=0.02,
    ),
)
_ACTIVE_TRACKERS = ('jsonl', )

model = dict(
    # Overlay GrootN17VLA subclass (fluxvla_ext/bf16_frozen_backbone.py): same weights and
    # state-dict keys, but hands the frozen vlm_backbone to FSDP as an ignored module so it
    # stays bf16 while keep_params_fp32=True keeps the trainable action head in fp32.
    type='GrootN17VLABf16FrozenBackbone',
    model_path=_N17_INIT_CKPT,
    embodiment_tag=_EMBODIMENT_KEY,
    processor_kwargs=dict(
        _delete_=True,
        **_PROCESSOR_KWARGS,
    ),
    state_dropout_prob=0.2,
    load_metadata=True,
    qwen3_runtime='compat_457',
    freeze_vlm_backbone=True,
    vlm_backbone=dict(
        type='GrootN17Qwen3Backbone',
        model_config=_QWEN3_VL_CONFIG,
        select_layer=16,
        reproject_vision=False,
        use_flash_attention=True,
        load_bf16=True,   # frozen backbone stays bf16 (FSDP-ignored, see model.type) = baseline's 986 BF16 backbone tensors
        qwen3_runtime='compat_457',
    ),
    vla_head=dict(type='GrootN17ActionHead'),
)

# Inference restores the complete FluxVLA checkpoint directly; the GR00T checkpoint is
# only a training initializer (same pattern as the upstream dual-Franka config).
inference_model = model.copy()
inference_model.update(
    model_path=None,
    load_metadata=False,
    load_pretrained_weights=False,
)

train_dataloader = dict(
    # 1 GPU x 32 samples, grad_accumulation_steps=1: the baseline's global batch of 32.
    per_device_batch_size=32,
    per_device_num_workers=4,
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
        seed=42,
        datasets=[
            dict(
                type='ParquetDataset',
                data_root_path=_DATASET_ROOT,
                statistic_name=_STATISTIC_NAME,
                action_key='action',
                use_delta=False,
                window_start_idx=0,
                # baseline used --eval-split 0.1; FluxVLA takes the first 90% by episode
                # order, Isaac-GR00T a seed-42 random 90% -- same fraction, not the same
                # episodes (see Task 11 report).
                train_episode_fraction=0.9,
                repeat_to_full_length=False,
                transforms=[
                    dict(
                        type='ProcessParquetInputs',
                        embodiment_id=_EMBODIMENT_ID,
                        parquet_keys=[
                            'observation.state',
                            'timestamp',
                            'actions',
                            'info',
                            'stats',
                            'action_masks',
                        ],
                        video_keys=[
                            'observation.images.head',
                            'observation.images.wrist_L',
                            'observation.images.wrist_R',
                        ],
                        name_mappings={
                            'observation.state': ['states'],
                            'actions': ['actions'],
                        },
                    ),
                    # RobocasaGR1N15Bridge removed: our parquet columns are already in
                    # N1.7 group order (left_arm, right_arm, left_hand, right_hand).
                    dict(
                        type='RelativeActions',
                        mask=_DELTA_MASK,
                    ),
                    dict(
                        type='NormalizeStatesAndActions',
                        state_key='states',
                        action_key='actions',
                        state_dim=132,
                        action_dim=132,
                        norm_type='quantile',
                        state_norm_type='quantile',
                        action_norm_type='min_max',
                        clip_norm=True,
                        normalization_epsilon=0.0,
                        preserve_input_dtype=True,
                        zero_constant_min_max_dims=True,
                    ),
                    dict(
                        type='PrepareStateActionTargets',
                        state_history_length=1,
                        action_horizon=_HORIZON,
                        valid_action_dim=26,
                        state_dropout_prob=0.2,
                    ),
                    dict(
                        type='GrootN17ImageAugmentationNoLetterbox',   # overlay: no LetterBoxPad (Isaac-GR00T parity)
                        embodiment_tag=_EMBODIMENT_KEY,
                        image_key='images',
                        output_image_key='images',
                        train_mode=True,
                        processor_kwargs=_PROCESSOR_KWARGS,
                    ),
                    dict(
                        type='QWen2VLImageTransform',
                        img_key='images',
                        size=dict(
                            shortest_edge=65536,
                            longest_edge=16777216,
                        ),
                        patch_size=16,
                        temporal_patch_size=2,
                        merge_size=2,
                        image_mean=[0.5, 0.5, 0.5],
                        image_std=[0.5, 0.5, 0.5],
                        to_tensor=True,
                    ),
                    dict(
                        type='ProcessPromptsWithImage',
                        tokenizer=dict(
                            type='PretrainedTokenizer',
                            model_path=_QWEN_TOKENIZER_PATH,
                            padding_side='left',
                            trust_remote_code=False,
                        ),
                        # RoboCasa's 180 fits one camera; three cameras tokenize to ~219,
                        # so use the upstream 3-camera (dual-Franka) value, same as inference.
                        max_len=320,   # no-letterbox 3-cam prompt is 291 tokens (= Isaac-GR00T's input_ids length); was 256
                        add_system=False,
                        add_assistant_stub=False,
                        task_pos='after_images',
                        image_tag_template='',
                        img_start='<|vision_start|>',
                        img_end='<|vision_end|>',
                        img_context_token='<|image_pad|>',
                        img_tokens_source='from_image_grid_thw',
                        image_grid_thw_key='image_grid_thw',
                        image_merge_size=2,
                        padding_side='left',
                        use_eos_as_pad=False,
                        truncate=False,
                        lowercase_task_description=True,
                        strip_task_punctuation=True,
                        attention_mask_dtype='int64',
                        output_keys=[
                            'lang_tokens',
                            'lang_masks',
                            'images',
                            'image_grid_thw',
                            'states',
                            'actions',
                            'action_masks',
                            'embodiment_ids',
                        ],
                    ),
                ],
                action_window_size=_HORIZON,
                require_full_window=True,
            ),
        ],
    ),
)

runner = dict(
    type='FSDPTrainRunner',
    max_steps=_MAX_STEPS,
    optimizer=dict(
        lr=5e-5,
        type='AdamW',
        weight_decay=1e-5,
    ),
    max_grad_norm=1.0,
    grad_accumulation_steps=1,
    sampler=None,
    save_iter_interval=10000,
    save_epoch_interval=1,
    max_keep_ckpts=2,
    collator=dict(
        type='DictCollator',
        keys=[
            'lang_tokens',
            'lang_masks',
            'images',
            'image_grid_thw',
            'states',
            'actions',
            'action_masks',
            'embodiment_ids',
        ],
    ),
    metric=dict(
        type='VLAMetric',
        active_trackers=_ACTIVE_TRACKERS,
        run_dir='work_dirs',
        grad_accumulation_steps=1,
        window_size=1),
    lr_scheduler=dict(
        type='linear-warmup+cosine-decay',
        warmup_ratio=0.05,
    ),
    enable_gradient_checkpointing=False,
    enable_mixed_precision_training=True,
    mixed_precision_dtype='bf16',
    # Baseline parity: fp32 master weights for the trainable action head (baseline: 1074 F32
    # action_head tensors) under bf16 autocast; the frozen backbone is excluded from this
    # fp32 unification via the FSDP ignored-module hook, so it is not upcast (the old
    # 80 GB / 2.25 s/step run). False would make the head bf16 and AdamW updates round to 0.
    keep_params_fp32=True,
    seed=42,
    sharding_strategy='no-shard',
    change_key_name=False,
)

# serve.py reads only inference.dataset and inference.denormalize_action, so there is no
# runner `type` and no `operator` here (the adapter owns the robot I/O).
inference = dict(
    dataset=dict(
        type='PrivateInferenceDataset',
        inject_model_path=False,
        embodiment_id=_EMBODIMENT_ID,
        statistic_name=_STATISTIC_NAME,
        img_keys=_VIDEO_KEYS,
        transforms=[
            dict(
                type='NormalizeStatesAndActions',
                state_key='states',
                action_key=None,
                state_dim=132,
                norm_type='quantile',
                clip_norm=True,
                normalization_epsilon=0.0,
                preserve_input_dtype=True,
            ),
            dict(
                type='PrepareStateActionTargets',
                state_history_length=1,
                action_horizon=_HORIZON,
                valid_action_dim=26,
                state_dropout_prob=0.0,
            ),
            dict(
                type='GrootN17ImageAugmentationNoLetterbox',   # overlay: no LetterBoxPad (Isaac-GR00T parity)
                embodiment_tag=_EMBODIMENT_KEY,
                image_key='images',
                output_image_key='images',
                train_mode=False,
                processor_kwargs=_PROCESSOR_KWARGS,
            ),
            dict(
                type='QWen2VLImageTransform',
                img_key='images',
                size=dict(
                    shortest_edge=65536,
                    longest_edge=16777216,
                ),
                patch_size=16,
                temporal_patch_size=2,
                merge_size=2,
                image_mean=[0.5, 0.5, 0.5],
                image_std=[0.5, 0.5, 0.5],
                to_tensor=True,
            ),
            dict(
                type='ProcessPromptsWithImage',
                tokenizer=dict(
                    type='PretrainedTokenizer',
                    model_path=_QWEN_TOKENIZER_PATH,
                    padding_side='left',
                    trust_remote_code=False,
                ),
                max_len=320,   # no-letterbox 3-cam prompt is 291 tokens (= Isaac-GR00T's input_ids length); was 256
                add_system=False,
                add_assistant_stub=False,
                task_pos='after_images',
                image_tag_template='',
                img_start='<|vision_start|>',
                img_end='<|vision_end|>',
                img_context_token='<|image_pad|>',
                img_tokens_source='from_image_grid_thw',
                image_grid_thw_key='image_grid_thw',
                image_merge_size=2,
                padding_side='left',
                use_eos_as_pad=False,
                truncate=False,
                lowercase_task_description=True,
                strip_task_punctuation=True,
                attention_mask_dtype='int64',
                output_keys=[
                    'lang_tokens',
                    'lang_masks',
                    'images',
                    'image_grid_thw',
                    'states',
                    'embodiment_ids',
                ],
            ),
        ],
    ),
    # min_max matches the training NormalizeStatesAndActions action_norm_type.
    denormalize_action=dict(
        type='DenormalizeDeltaAction',
        statistic_name=_STATISTIC_NAME,
        norm_type='min_max',
        action_dim=26,
        delta_action_mask=_DELTA_MASK,
    ),
)

# Never run FluxVLA's LIBERO evaluator; drop the `eval` inherited from _base_.
eval = None
