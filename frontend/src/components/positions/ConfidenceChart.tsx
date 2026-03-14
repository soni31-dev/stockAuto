import type { ConfidenceBreakdownResponse, DimensionScores } from '@/lib/types'
import { DIMENSIONS } from '@/lib/dimensions'

interface ConfidenceChartProps {
  breakdown: ConfidenceBreakdownResponse | null
  isLoading: boolean
  error: string | null
}

function getScore(scores: DimensionScores, key: string): number {
  return (scores[key as keyof DimensionScores] as number) ?? 0
}

export default function ConfidenceChart({ breakdown, isLoading, error }: ConfidenceChartProps) {
  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-4 text-muted-foreground text-sm">
        Loading confidence data...
      </div>
    )
  }

  if (error === 'not_found' || (!breakdown && !isLoading)) {
    return (
      <div className="text-center py-4 text-muted-foreground text-sm">
        Confidence data not available
      </div>
    )
  }

  if (error) {
    return (
      <div className="text-center py-4 text-red-400 text-sm">
        Failed to load confidence data
      </div>
    )
  }

  if (!breakdown) return null

  const { final_score, dimension_breakdown, dimension_weights } = breakdown

  // Calculate bar segment widths: weight * (score / 100) gives the filled portion
  // Total bar represents 100%, each dimension gets its weight as max width
  const segments = DIMENSIONS.map((dim) => {
    const score = getScore(dimension_breakdown, dim.key)
    const weight = getScore(dimension_weights, dim.key)
    return { ...dim, score, weight }
  })

  return (
    <div className="space-y-3">
      {/* Score header */}
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-muted-foreground">Confidence Score</span>
        <span className="text-2xl font-bold">{final_score}<span className="text-sm text-muted-foreground font-normal">/100</span></span>
      </div>

      {/* Stacked bar */}
      <div className="flex h-6 rounded-md overflow-hidden bg-muted/30">
        {segments.map((seg) => (
          <div
            key={seg.key}
            className="flex"
            style={{ width: `${seg.weight * 100}%` }}
          >
            <div
              style={{
                width: `${seg.score}%`,
                backgroundColor: seg.color,
              }}
              className="transition-all duration-300"
            />
            <div
              style={{ width: `${100 - seg.score}%` }}
              className="bg-muted/20"
            />
          </div>
        ))}
      </div>

      {/* Dimension labels with scores */}
      <div className="grid grid-cols-3 gap-x-6 gap-y-1.5">
        {segments.map((seg) => (
          <div key={seg.key} className="flex items-center gap-2 text-xs">
            <span
              className="inline-block w-2.5 h-2.5 rounded-sm flex-shrink-0"
              style={{ backgroundColor: seg.color }}
            />
            <span className="text-muted-foreground">{seg.label}</span>
            <span className="font-mono ml-auto">{seg.score.toFixed(0)}</span>
          </div>
        ))}
      </div>

      {/* Accessible text alternative */}
      <div className="sr-only">
        Confidence score {final_score} out of 100.
        {segments.map((seg) => ` ${seg.label}: ${seg.score.toFixed(0)} out of 100.`).join('')}
      </div>
    </div>
  )
}
