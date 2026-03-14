import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Label } from '@/components/ui/label'
import type { ConfigParameter } from '@/lib/types'

interface ParamEditorProps {
  param: ConfigParameter
  dirtyValue: string | undefined
  error: string | undefined
  onUpdate: (name: string, value: string, param: ConfigParameter) => void
}

export default function ParamEditor({ param, dirtyValue, error, onUpdate }: ParamEditorProps) {
  const currentValue = dirtyValue ?? param.parameter_value
  const isDisabled = !param.is_editable

  const rangeText = param.min_value !== null && param.max_value !== null
    ? `${param.min_value} – ${param.max_value}`
    : null

  if (param.data_type === 'bool') {
    const checked = currentValue.toLowerCase() === 'true' || currentValue === '1'
    return (
      <div className="flex items-center justify-between py-2.5 px-1 border-b border-border/30">
        <div className="flex-1 min-w-0">
          <Label className="text-sm font-medium">{param.parameter_name.replace(/_/g, ' ')}</Label>
          {param.description && (
            <p className="text-xs text-muted-foreground mt-0.5 truncate">{param.description}</p>
          )}
        </div>
        <Switch
          checked={checked}
          onCheckedChange={(val) => onUpdate(param.parameter_name, val ? 'true' : 'false', param)}
          disabled={isDisabled}
        />
      </div>
    )
  }

  return (
    <div className="py-2.5 px-1 border-b border-border/30">
      <div className="flex items-start gap-4">
        <div className="flex-1 min-w-0">
          <Label className="text-sm font-medium">{param.parameter_name.replace(/_/g, ' ')}</Label>
          {param.description && (
            <p className="text-xs text-muted-foreground mt-0.5">{param.description}</p>
          )}
        </div>
        <div className="w-36 flex-shrink-0">
          <Input
            type={param.data_type === 'int' || param.data_type === 'float' ? 'number' : 'text'}
            step={param.data_type === 'float' ? '0.01' : param.data_type === 'int' ? '1' : undefined}
            value={currentValue}
            onChange={(e) => onUpdate(param.parameter_name, e.target.value, param)}
            disabled={isDisabled}
            className={`h-8 text-sm font-mono ${error ? 'border-red-500' : ''} ${isDisabled ? 'opacity-50' : ''}`}
          />
          <div className="flex justify-between mt-0.5">
            {rangeText && <span className="text-xs text-muted-foreground">{rangeText}</span>}
            {error && <span className="text-xs text-red-400 ml-auto">{error}</span>}
          </div>
        </div>
      </div>
    </div>
  )
}
