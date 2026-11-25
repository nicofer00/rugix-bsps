# Rugix BSP: publish NVIDIA's out-of-tree kernel modules (nvgpu, cameras,
# display, ...) as a tarball in DEPLOY_DIR_IMAGE. The BSP extractor unpacks it
# into roots/system (Debian merged-/usr layout).
inherit deploy

do_deploy() {
    rm -rf ${WORKDIR}/rugix-deploy
    install -d ${WORKDIR}/rugix-deploy/usr/lib
    cp -a ${D}${nonarch_base_libdir}/modules ${WORKDIR}/rugix-deploy/usr/lib/
    install -d ${DEPLOYDIR}
    tar -C ${WORKDIR}/rugix-deploy --owner=0 --group=0 -czf ${DEPLOYDIR}/rugix-nvidia-kernel-oot.tgz ./usr
}
addtask deploy after do_install before do_build
