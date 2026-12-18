/** The "pool" motif under the sign-in headline: a field of entries (rings) with one winner
 * (the gold ball) lifted out, leaving its dot behind. Coordinates are from the Penpot board,
 * in the brand panel's 720 × 900 frame; the motif shows its bottom 380 px. Colours come from
 * the theme (components.css), so it sits on any dark surface. */

const RINGS = [
  [160, 660], [187, 731], [262, 711], [39, 809], [350, 823], [653, 867], [204, 786], [211, 641],
  [438, 691], [230, 879], [382, 859], [73, 848], [395, 756], [155, 878], [281, 755], [663, 766],
  [589, 882], [132, 775], [240, 823], [272, 871], [441, 779], [700, 780], [644, 797], [555, 704],
  [260, 665], [643, 905], [538, 870], [308, 852], [698, 839], [693, 689], [48, 896], [596, 747],
  [179, 911], [203, 680], [484, 889], [430, 895], [339, 789], [506, 818], [109, 839], [52, 699],
  [695, 622], [574, 796], [638, 731], [307, 690], [508, 770], [638, 681], [700, 905], [347, 707],
  [594, 688], [356, 911], [26, 664], [403, 822], [72, 790], [396, 697], [404, 650], [26, 864],
  [42, 746], [519, 901], [93, 888], [307, 893], [505, 721], [147, 842], [186, 857], [518, 669],
  [596, 831], [129, 911], [154, 714], [168, 798], [554, 912], [450, 862], [223, 746], [144, 619],
  [662, 830], [282, 621], [101, 627], [430, 736], [98, 746], [241, 784], [561, 758], [320, 620],
  [559, 618], [78, 672], [470, 656], [281, 816], [359, 621], [347, 874], [458, 811], [346, 744],
  [599, 619], [18, 778], [43, 623], [114, 705], [615, 651], [343, 662], [513, 634], [566, 664],
  [553, 837], [658, 630], [700, 730], [312, 726], [475, 758], [484, 851], [391, 904], [374, 793],
  [115, 663], [613, 780], [266, 913], [14, 911], [537, 796], [477, 695], [168, 762], [245, 624],
  [475, 617], [16, 714], [202, 823], [608, 914], [181, 620], [296, 655], [107, 803],
] as const

function Rings() {
  return (
    <g className="pool__rings">
      {RINGS.map(([x, y]) => (
        <circle key={`${x},${y}`} cx={x} cy={y} r="14" />
      ))}
    </g>
  )
}

export function PoolMotif({ className }: { className?: string }) {
  return (
    <svg
      className={className ? `pool ${className}` : 'pool'}
      viewBox="0 520 720 380"
      preserveAspectRatio="xMidYMax slice"
      aria-hidden="true"
    >
      <Rings />
      <circle className="pool__dot" cx="430.4" cy="623.7" r="4.9" />
      <circle className="pool__ball" cx="430.4" cy="567.7" r="16.8" />
    </svg>
  )
}

/** Tiles of the field side by side, at the board's own scale. */
const TILES = 4
const BAND_TOP = 545
/** The band's height, also set on ``.pool-band`` in components.css: the CSP allows no inline
 * style, and a pre-rendered ``style`` attribute would be dropped. */
const BAND_HEIGHT = 200

/** The pool as a band across a page's full width (home, pricing): the field repeated at actual
 * size, centred and cropped by its box, with the one gold ball in the middle tile. */
export function PoolBand({ className }: { className?: string }) {
  const width = 720 * TILES
  return (
    <div className={className ? `pool-band ${className}` : 'pool-band'} aria-hidden="true">
      <svg className="pool" width={width} height={BAND_HEIGHT} viewBox={`0 ${BAND_TOP} ${width} ${BAND_HEIGHT}`}>
        {Array.from({ length: TILES }, (_, i) => (
          <g key={i} transform={`translate(${720 * i} 0)`}>
            <Rings />
          </g>
        ))}
        <circle className="pool__dot" cx={720 + 430.4} cy="623.7" r="4.9" />
        <circle className="pool__ball" cx={720 + 430.4} cy="567.7" r="16.8" />
      </svg>
    </div>
  )
}
