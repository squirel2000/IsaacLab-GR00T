# Environment interface cards

One YAML file per platform describes the calls, conventions, limits, failure behaviour and F0
channels available to a skill. Use the template in `agents/shared/skillkit/templates/env_interface.yaml`
and run `skillkit.py check-env <file>`. An agent may propose a card; a human confirms it after
checking the interface and evidence. Unknown values stay null.
