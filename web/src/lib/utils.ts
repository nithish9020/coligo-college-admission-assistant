import { extendTailwindMerge } from 'tailwind-merge'

export type ClassValue =
  | string
  | number
  | boolean
  | undefined
  | null
  | { [key: string]: boolean | number | string | null | undefined }
  | ClassValue[]

// Teach tailwind-merge about the Coligo typography helpers so they don't get
// treated as unknown utilities when combined with font-size classes.
const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      'font-size': ['t-display', 't-title', 't-body', 't-micro', 't-label', 't-num']
    }
  }
})

const flatten = (inputs: ClassValue[]): string => {
  const classes: string[] = []

  const process = (val: ClassValue) => {
    if (!val) return
    if (typeof val === 'string' || typeof val === 'number') {
      classes.push(String(val))
    } else if (Array.isArray(val)) {
      val.forEach(process)
    } else if (typeof val === 'object') {
      for (const [key, value] of Object.entries(val)) {
        if (value) {
          classes.push(key)
        }
      }
    }
  }

  inputs.forEach(process)
  return classes.join(' ')
}

export function cn(...inputs: ClassValue[]): string {
  return twMerge(flatten(inputs))
}
