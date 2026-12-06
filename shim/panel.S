/* CPU exceptions arrive with the SDK's saved OSContext in r3. Preserve the
 * SDK dispatcher and recoverable handlers; only its terminal dump calls here. */
.section .text
.global shim_panel_exception, shim_panel_board, shim_panel_test_dsi
shim_panel_exception:
    mfmsr 0
    rlwinm 0,0,0,17,15
    mtmsr 0
    isync
    lis 1,shim_panel_stack_top@ha
    addi 1,1,shim_panel_stack_top@l
    li 0,0
    stw 0,0(1)
    b shim_panel_exception_impl
shim_panel_board:
    /* SPRG2/3 are scratch after interrupts stop; no old-stack stores. */
    mtspr 274,0
    mtspr 275,12
    mfmsr 0
    rlwinm 0,0,0,17,15
    mtmsr 0
    isync
    lis 12,shim_panel_registers@ha
    addi 12,12,shim_panel_registers@l
    stmw 0,0(12)
    mfspr 0,274
    stw 0,0(12)
    mfspr 0,275
    stw 0,48(12)
    mfcr 0
    stw 0,128(12)
    mflr 0
    stw 0,132(12)
    stw 0,144(12)
    mfctr 0
    stw 0,136(12)
    mfxer 0
    stw 0,140(12)
    mfmsr 0
    stw 0,148(12)
    lis 1,shim_panel_stack_top@ha
    addi 1,1,shim_panel_stack_top@l
    li 0,0
    stw 0,0(1)
    b shim_panel_board_impl
shim_panel_test_dsi:
    lis 14,0x1414
    ori 14,14,0x1414
    lis 15,0x1515
    ori 15,15,0x1515
    lis 31,0x3131
    ori 31,31,0x3131
    lis 12,0x9000
    ori 12,12,0x1234
.global shim_panel_test_fault_pc
shim_panel_test_fault_pc:
    lwz 0,0(12)
    b .
.section .bss
.balign 32
    .skip 8192
shim_panel_stack_top:
    .skip 32
