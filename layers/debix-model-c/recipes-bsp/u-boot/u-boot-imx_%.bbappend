FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"

# Use DEBIX Model C U-Boot sources (LF v2023.04 / L6.1.36).
UBOOT_SRC = "git://github.com/debix-tech/uboot-nxp-debix.git;protocol=https"
SRCBRANCH = "lf_v2023.04-L6.1.36-2.1.0-debix_model_c"
SRCREV = "3e9c4bed22997b7b1656d0bc12628be1416795cc"
LOCALVERSION = "-debix-model-c"

SRC_URI:append = " file://debix-model-c.cfg"
