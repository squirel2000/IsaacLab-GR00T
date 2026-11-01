# vcpkg tinygltf v2.9.6 SHA512 mismatch (2026-10-12)

GitHub now serves a differently-packed tarball for syoyo/tinygltf v2.9.6.
Extracted contents are byte-identical to tag commit 26422192e2908a562b641175dde18489824e609e
(verified with diff -rq against a git clone, 1344 files), but the .tar.gz hash changed:

- vcpkg expects: 89397dc2c8884a54ea0c370251449459a200057b5e470210c4468f43c4623947500630b1a67ff6319e0998e648487367398f134711bc7d2c42ebdbd7097770b3
- GitHub serves: f736b30a55fcbb3b80bf25240e0ab2f50c57c380e1425efc30ce1b987f9167ea4b56d98f89e34947c3d77f1fb0b895c01e2dbfa10ddf7210c320ec55fd77b700

Workaround: edit SHA512 in ~/.cache/vcpkg/registries/git-trees/c5edbac51522b64ff965ab1365cf5482c54d5a29/portfile.cmake (backup: portfile.cmake.orig).
Applies to any vcpkg build of libuipc (UniVTAC isaac51 and isaac45).

## Second instance: tinygltf v2.9.3 (isaac45, older vcpkg baseline)

Same cause. Extracted tarball is byte-identical to tag v2.9.3 (commit 14ba27113ebd507ebeb7cba8ecaeab8df3921b27;
diff -rq against a git clone, 1344 files, no differences).

- vcpkg expects: 91b5802860eecfed25dcbe766e75ec41d307942a9a7fb6efb8d1090f32604ca598383291194757b33608e9afac48e6308a0b543bd696d58e73ecafc44238ca99
- GitHub serves: 6dbcff3ea602d0aa45ddd87a87d32ab5ab5453901891dbccfbc660746fe11c5bd814d6f74707244351dd6326e17f6d9ad7c384417db126122cc4a2cba20b205c

Correction: 7958c182… is the tinygltf 2.8.22 tree (edit there is irrelevant and can be reverted from .orig).
The 2.9.3 portfile actually used by isaac45 lives in the project-local vcpkg:
engines/sim/UniVTAC-isaac45/.cache/toolchains/vcpkg/buildtrees/versioning_/versions/tinygltf/79294fe8043f1405ad2595c7e4847e597951e3b5/portfile.cmake (backup: portfile.cmake.orig); SHA512 replaced there.
