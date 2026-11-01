#!/usr/bin/env bash
# Download a GR00T checkpoint directory from Pegasus reliably (big files are split server side in 200 MB parts), verify EVERY file by
# size + sha256 against the remote, and only then delete the local parts and the remote directory (user rule: clean up after download+verify).
# usage: dl_gr00t_ckpt.sh <remote_dir_relative_to_/data/VLA/tingying/b2d> <local_dir>
set -uo pipefail
REL=$1; LOC=$2
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness
RD=/data/VLA/tingying/b2d/$REL
STAGE=/data/VLA/tingying/b2d/_dl_stage_$(basename $REL)
mkdir -p "$LOC"
# 1. remote: manifest (relative path, size, sha256) of every file except the tensorboard runs, and 200 MB parts of every file > 200 MB
./pg run "set -e; rm -rf $STAGE; mkdir -p $STAGE; cd $RD; find . -type f ! -path './runs/*' | sort > $STAGE/files.txt; : > $STAGE/manifest.txt; while read f; do s=\$(stat -c %s \"\$f\"); h=\$(sha256sum \"\$f\" | cut -c1-64); echo \"\$f \$s \$h\" >> $STAGE/manifest.txt; if [ \$s -gt 209715200 ]; then n=\$(echo \"\${f#./}\" | tr '/' '_'); split -b 200M -d -a 2 \"\$f\" $STAGE/\$n.part_; fi; done < $STAGE/files.txt; cat $STAGE/manifest.txt" > /tmp/dl_manifest_raw.txt 2>&1
grep -E '^\./' /tmp/dl_manifest_raw.txt > /tmp/dl_manifest.txt
echo "remote files: $(wc -l < /tmp/dl_manifest.txt)"
[ -s /tmp/dl_manifest.txt ] || { echo "NO MANIFEST"; exit 1; }
# 2. local: fetch each file (or its parts), rebuild, compare
BAD=0
while read f s h; do
  rel=${f#./}; mkdir -p "$LOC/$(dirname $rel)"
  if [ "$s" -gt 209715200 ]; then
    n=$(echo "${f#./}" | tr '/' '_')
    parts=$(./pg run "ls $STAGE | grep -F '$n.part_' | sort" 2>&1 | grep -F "$n.part_")
    : > "$LOC/$rel"
    for p in $parts; do
      rm -f "/tmp/dl_part_$p.bin"        # unique destination per part: pg get skips an existing same-size file (would repeat the first part)
      ./pg get VLA/tingying/b2d/_dl_stage_$(basename $REL)/$p "/tmp/dl_part_$p.bin" > /dev/null 2>&1 || { echo "FAIL part $p"; BAD=1; }
      cat "/tmp/dl_part_$p.bin" >> "$LOC/$rel"; rm -f "/tmp/dl_part_$p.bin"
    done
  else
    ./pg get VLA/tingying/b2d/$REL/$rel "$LOC/$rel" > /dev/null 2>&1 || { echo "FAIL $rel"; BAD=1; }
  fi
  ls_=$(stat -c %s "$LOC/$rel" 2>/dev/null || echo 0); lh=$(sha256sum "$LOC/$rel" 2>/dev/null | cut -c1-64)
  if [ "$ls_" = "$s" ] && [ "$lh" = "$h" ]; then echo "OK $rel $s"; else echo "MISMATCH $rel (local $ls_ vs $s)"; BAD=1; fi
done < /tmp/dl_manifest.txt
rm -f /tmp/dl_part.bin
# 3. cleanup only if everything matched
if [ "$BAD" = 0 ]; then
  ./pg run "rm -rf $STAGE $RD; df -h /data | tail -1" 2>&1 | tail -1
  echo "VERIFIED_AND_CLEANED $REL"
else
  ./pg run "rm -rf $STAGE" > /dev/null 2>&1
  echo "VERIFY_FAILED $REL (remote model dir kept)"
fi
echo DL_GR00T_DONE
