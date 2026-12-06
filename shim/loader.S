/* Apploader-safe entry. Copy to reserved high RAM before the SDK clears arena. */
.section .text,"ax"
.global shim_load_entry, shim_bss_begin, shim_load_ready
shim_load_entry:
    lis 6,0x806f
    ori 6,6,0x100
    lis 7,0x8176
    lis 8,__shim_data_size@h
    ori 8,8,__shim_data_size@l
    srwi 9,8,2
    mtctr 9
1:  lwz 10,0(6)
    stw 10,0(7)
    addi 6,6,4
    addi 7,7,4
    bdnz 1b
shim_bss_begin:
    /* Zero NOLOAD BSS on real hardware, where RAM need not start at zero. */
    lis 8,__shim_bss_size@h
    ori 8,8,__shim_bss_size@l
    srwi 9,8,2
    cmpwi 9,0
    beq 4f
    mtctr 9
    li 10,0
5:  stw 10,0(7)
    addi 7,7,4
    bdnz 5b
4:  lis 8,__shim_runtime_size@h
    ori 8,8,__shim_runtime_size@l
    lis 7,0x8176
    srwi 9,8,5
    mtctr 9
2:  dcbf 0,7
    addi 7,7,32
    bdnz 2b
    sync
    lis 7,0x8176
    srwi 9,8,5
    mtctr 9
3:  icbi 0,7
    addi 7,7,32
    bdnz 3b
    sync
    isync
shim_load_ready:
    lis 12,0x8000
    ori 12,12,0x3154
    mtctr 12
    bctr
