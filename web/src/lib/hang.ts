import { customerNumber } from '../state/store'

// How each slip hangs, fixed per customer so C1 never jumps on an update:
// tilt in degrees, how far off-centre the clip grips it, how low it hangs.
const hangs = [
  { tilt: -1.8, shift: -10, drop: 0 },
  { tilt: 1.4, shift: 8, drop: 7 },
  { tilt: -1.1, shift: 3, drop: 3 },
  { tilt: 2.0, shift: -6, drop: 10 },
  { tilt: -1.5, shift: 12, drop: 5 },
  { tilt: 1.2, shift: -4, drop: 1 },
]

export const hangFor = (customerId: string) =>
  hangs[(customerNumber(customerId) - 1 + hangs.length) % hangs.length]
