# Rugix BSP: also deploy NVIDIA's prebuilt L4TLauncher (BOOTAA64.efi) for the
# nvbootctrl boot-flow variant's EFI system partition.
do_deploy:append() {
    install -d ${DEPLOYDIR}/rugix-l4t-launcher
    install -m 0644 ${B}/BOOTAA64.efi ${DEPLOYDIR}/rugix-l4t-launcher/BOOTAA64.efi
}
