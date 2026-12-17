.text
.globl tide_clamp
.type tide_clamp, @function
tide_clamp:
    movq %rdi, %rax
    movq $3, %rcx
    cmpq %rcx, %rax
    cmovg %rcx, %rax
    movq $-3, %rcx
    cmpq %rcx, %rax
    cmovl %rcx, %rax
    ret
.size tide_clamp, .-tide_clamp
.section .note.GNU-stack,"",@progbits
