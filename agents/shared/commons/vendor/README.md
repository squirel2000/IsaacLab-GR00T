# External skill libraries

One `<library>.lock` per reviewed external library (lowest priority: used only when no own skill fits):

```yaml
library: <name>
source: <repo url>
commit: <sha>
digest: <sha256 of the vendored tree>
licence: <spdx>
bundles:                     # per bundle / skill: verdict after our own admission run
  - {name: <bundle>, verdict: rejected | screening | admitted, evidence: <run path>, note: ""}
```

None is locked yet.
