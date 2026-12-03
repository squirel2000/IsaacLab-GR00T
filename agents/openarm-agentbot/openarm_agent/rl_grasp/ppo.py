"""Small, explicit rsl_rl 3.1.2 configuration shared by train and benchmark."""


def runner_cfg(horizon):
    return {
        "num_steps_per_env": horizon, "save_interval": 25, "logger": "tensorboard",
        "obs_groups": {"policy": ["actor"], "critic": ["critic"]},
        "policy": {"class_name": "ActorCritic", "actor_hidden_dims": [256, 128, 64],
                   "critic_hidden_dims": [256, 128, 64], "activation": "elu",
                   "init_noise_std": 0.15, "noise_std_type": "log",
                   "actor_obs_normalization": True, "critic_obs_normalization": True},
        "algorithm": {"class_name": "PPO", "num_learning_epochs": 5, "num_mini_batches": 4,
                      "learning_rate": 3e-4, "schedule": "adaptive", "gamma": 0.999, "lam": 0.99,
                      "entropy_coef": 0.001, "desired_kl": 0.01, "max_grad_norm": 1.0,
                      "value_loss_coef": 1.0, "use_clipped_value_loss": True, "clip_param": 0.2},
    }


def zero_actor_output(policy):
    """Initialize mean to zero; exploration noise is still sampled by PPO."""
    import torch

    output = [module for module in policy.actor.modules() if isinstance(module, torch.nn.Linear)][-1]
    torch.nn.init.zeros_(output.weight)
    torch.nn.init.zeros_(output.bias)
