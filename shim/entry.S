/* Fixed entry addresses used by the USA patch table. No startup/runtime. */
.section .entry,"ax"
.global shim_report, shim_arena_hi, shim_di_command, shim_read_original
shim_report:
    b shim_report_impl
.org 0x40
shim_arena_hi:
    lis 4,0x8176
    cmplw 3,4
    ble 1f
    mr 3,4
1:  stw 3,-20992(13)
    blr
.org 0x80
shim_di_command:
    b shim_di_command_impl
.org 0x100
    b shim_di_read_impl
.org 0x140
    b shim_di_write_impl
.org 0x180
    b shim_di_inquiry_impl
.org 0x1c0
    b shim_di_execute_impl
.org 0x200
shim_read_original:
    mflr 0
    b original_read_tail
.org 0x240
    b shim_di_selftest_impl
 .org 0x280
    b shim_exi_disconnect
.org 0x2c0
    b shim_exi_connect
.org 0x300
    b shim_exi_write_reg
.org 0x340
    b shim_exi_read_reg
.org 0x380
    b shim_exi_write_block
.org 0x3c0
    b shim_exi_read_block
.org 0x400
    b shim_exi_wait
.org 0x440
    b shim_exi_irq_status
.org 0x480
    b shim_exi_irq_ack
.org 0x4c0
    b shim_exi_irq_mask_write
.org 0x500
    b shim_exi_irq_mask_read
.org 0x540
    b shim_exi_control
.org 0x580
    b shim_exi_callback
.org 0x5c0
    b shim_si_transfer
.org 0x600
    b shim_si_busy
.org 0x640
.global shim_si_original
shim_si_original:
    mflr 0
    b original_si_tail
.org 0x680
.global shim_si_busy_original
shim_si_busy_original:
    lis 4,0x8068
    b original_si_busy_tail
.org 0x6c0
    b shim_coin_init
.org 0x700
.global shim_coin_original
shim_coin_original:
    stwu 1,-32(1)
    b original_coin_tail
.org 0x740
    b shim_reboot
.org 0x780
    b shim_saved_region
.org 0x7c0
.global shim_reboot_switch_stack
shim_reboot_switch_stack:
    lis 1,shim_reboot_stack_top@ha
    addi 1,1,shim_reboot_stack_top@l
    li 0,0
    stw 0,0(1)
    b shim_reboot_load
.org 0x800
    /* Allocation return: r5 is HeapDesc, r3 is the returned pointer. */
    stwu 1,-32(1)
    mflr 0
    stw 0,36(1)
    stw 3,8(1)
    mr 3,5
    bl shim_heap_observe
    lwz 3,8(1)
    lwz 0,36(1)
    mtlr 0
    addi 1,1,32
    blr
.org 0x840
    stwu 1,-32(1)
    mflr 0
    stw 0,36(1)
    bl shim_heap_failed
    lwz 0,36(1)
    mtlr 0
    li 3,0
    addi 1,1,32
    blr
.org 0x880
    b shim_vi_wait
.org 0x8c0
.global shim_vi_original
shim_vi_original:
    mflr 0
    b original_vi_wait_tail
.org 0x900
    b shim_result_create
.org 0x940
.global shim_result_original
shim_result_original:
    stwu 1,-16(1)
    b original_result_tail
.org 0x980
    b shim_panel_exception
.org 0x9c0
    b shim_panel_test_cpu
.org 0xa00
    b shim_panel_test_board
.org 0xa40
.global shim_panel_test_mode
shim_panel_test_mode:
    .long 0
#ifdef GP2_MEMCARD
.org 0xa80
    /* Read-only card-flow observation; original constructor prologue follows. */
    lis 12,shim_card_flow@ha
    stw 3,shim_card_flow@l(12)
    stwu 1,-32(1)
    b original_card_flow_tail
#endif
.org 0x1000
.section .persist,"aw",@nobits
.balign 32
    .skip 8192
shim_reboot_stack_top:
    .skip 32
