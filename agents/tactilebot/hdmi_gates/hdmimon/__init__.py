"""hdmimon: read-only monitor for HDMI ForceHarness sim episodes.

Modelled on ForceHarness fhmon (vendored in third_party/forceharness_fhmon, MIT): the server reads
episode outputs and never writes inside episode folders. Adds four HDMI panels (node/phase lane,
per-call source tag, escalation layer, in-hand rotation R13 + force traces).

Modules: data (discovery, metrics, cache), live (chain.log / run.log tails), exporter (fhmon
episode.json / action_NN.json layout), svg + pages (inline-SVG HTML), server (stdlib http.server).
"""

__version__ = "0.1.0"
