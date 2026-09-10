# Use DEBIX Model C kernel sources (LF 6.1.36).
KERNEL_SRC = "git://github.com/debix-tech/linux-nxp-debix.git;protocol=https;branch=${SRCBRANCH}"
SRCBRANCH = "lf_6.1.36-debix_model_c"
KBRANCH = "${SRCBRANCH}"
SRCREV = "a39fd1e2ece5763db51ea90e5e5a9c44a6a66492"
LOCALVERSION = "-debix-model-c"
