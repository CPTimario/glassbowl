export const CODE_LENGTH = 6

/** The digits of ``text``, at most ``CODE_LENGTH``: what's left of a pasted "481 203". */
export const codeDigits = (text: string) => text.replace(/\D/g, '').slice(0, CODE_LENGTH)

/** Empty boxes for a code. */
export const emptyCode = (): string[] => Array.from({ length: CODE_LENGTH }, () => '')
