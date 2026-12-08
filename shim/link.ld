OUTPUT_ARCH(powerpc)
ENTRY(shim_report)
original_read_tail = 0x802856a4;
original_si_tail = 0x80281828;
original_si_busy_tail = 0x80280d20;
original_coin_tail = 0x80289b58;
original_vi_wait_tail = 0x8025e944;
original_result_tail = 0x80247c44;
original_card_flow_tail = 0x801bad20;
SECTIONS {
  . = 0x81760000;
  .shim : {
    KEEP(*(.entry))
    *(.text*) *(.rodata*) *(.data*) *(.sdata*)
    . = ALIGN(32);
  }
  __shim_data_size = SIZEOF(.shim);
  .bss (NOLOAD) : {
    *(.bss*) *(.sbss*) *(COMMON)
    . = ALIGN(32);
  }
  __shim_clear_begin = ADDR(.bss);
  __shim_clear_end = .;
  .persist (NOLOAD) : {
    __shim_persist_begin = .;
    *(.persist)
    . = ALIGN(32);
    __shim_persist_end = .;
  }
  __shim_bss_size = . - ADDR(.bss);
  __shim_runtime_size = . - 0x81760000;
  /DISCARD/ : { *(.comment) *(.eh_frame*) *(.note*) }
  ASSERT(__shim_runtime_size <= 0x40000, "shim exceeds 256 KiB")
}
