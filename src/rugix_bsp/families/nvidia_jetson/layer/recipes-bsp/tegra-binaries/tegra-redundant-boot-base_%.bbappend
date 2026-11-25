# Rugix BSP: publish nvbootctrl (NVIDIA prebuilt) for the nvbootctrl boot-flow
# variant. The Rugix controller writes /etc/nv_boot_control.conf itself.
inherit deploy

do_deploy() {
    rm -rf ${WORKDIR}/rugix-deploy
    install -d ${WORKDIR}/rugix-deploy/usr/sbin
    install -m 0755 ${D}${sbindir}/nvbootctrl ${WORKDIR}/rugix-deploy/usr/sbin/
    install -d ${DEPLOYDIR}
    tar -C ${WORKDIR}/rugix-deploy --owner=0 --group=0 -czf ${DEPLOYDIR}/rugix-nvbootctrl.tgz ./usr
}
addtask deploy after do_install before do_build
