# Rugix BSP: publish the Tegra firmware (GPU ga10b, VIC, XUSB, Wi-Fi/BT) as a
# tarball in DEPLOY_DIR_IMAGE for roots/system/usr/lib/firmware.
inherit deploy

do_deploy() {
    rm -rf ${WORKDIR}/rugix-deploy
    install -d ${WORKDIR}/rugix-deploy/usr/lib
    cp -a ${D}${nonarch_base_libdir}/firmware ${WORKDIR}/rugix-deploy/usr/lib/
    install -d ${DEPLOYDIR}
    tar -C ${WORKDIR}/rugix-deploy --owner=0 --group=0 -czf ${DEPLOYDIR}/rugix-tegra-firmware.tgz ./usr
}
addtask deploy after do_install before do_build
