// System V AMD64 ABI. RDI points at signed 64-bit samples, RSI holds the count.
// Sum absolute differences of consecutive samples into RAX.
    .text
    .globl signal_variation
    .hidden signal_variation
    .type signal_variation, @function
signal_variation:
    xorl    %eax, %eax
    cmpq    $2, %rsi
    jb      .Ldone
    movq    (%rdi), %rdx
    decq    %rsi
.Lnext:
    movq    8(%rdi), %rcx
    subq    %rcx, %rdx        // previous - current
    movq    %rdx, %r8
    negq    %r8
    cmovsq  %rdx, %r8         // select the nonnegative difference
    addq    %r8, %rax
    movq    %rcx, %rdx
    addq    $8, %rdi
    decq    %rsi
    jne     .Lnext
.Ldone:
    ret
    .size signal_variation, .-signal_variation
    .section .note.GNU-stack,"",@progbits
