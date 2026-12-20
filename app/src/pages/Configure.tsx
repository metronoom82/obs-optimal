import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router'
import { 
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  RotateCw,
  Save,
  Shield,
  FolderOpen,
  FileCheck,
  Monitor
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import type { OptimizedSettings } from '@/types'

interface ConfigStep {
  id: string
  label: string
  icon: any
  status?: 'pending' | 'running' | 'success' | 'error'
  description?: string
}

export default function Configure() {
  const navigate = useNavigate()
  const location = useLocation()
  const settings = location.state?.settings as OptimizedSettings | undefined
  const [isConfiguring, setIsConfiguring] = useState(false)
  const [isComplete, setIsComplete] = useState(false)
  const [_error, setError] = useState('')
  const [currentStepIndex, setCurrentStepIndex] = useState(0)

  const defaultSteps: ConfigStep[] = [
    { id: 'backup', label: 'Backup huidige configuratie', icon: Shield },
    { id: 'video', label: 'Video-instellingen toepassen', icon: Monitor },
    { id: 'output', label: 'Output-instellingen toepassen', icon: Save },
    { id: 'audio', label: 'Audio-sporen configureren', icon: FileCheck },
    { id: 'restart', label: 'Configuratie opslaan', icon: FolderOpen },
  ]

  const [steps, setSteps] = useState<ConfigStep[]>(defaultSteps)

  const runConfiguration = async () => {
    if (!settings) return
    
    setIsConfiguring(true)
    setIsComplete(false)
    setSteps(defaultSteps.map(s => ({ ...s, status: 'pending' as const })))
    setCurrentStepIndex(0)

    for (let i = 0; i < defaultSteps.length; i++) {
      setCurrentStepIndex(i)
      setSteps(prev => prev.map((s, idx) => 
        idx === i ? { ...s, status: 'running' as const } : s
      ))
      
      if (i === defaultSteps.length - 1) {
        // Laatste stap: echte API call
        try {
          const res = await fetch('http://localhost:8090/api/apply', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(settings)
          })
          const data = await res.json()
          if (!res.ok || !data.success) throw new Error(data.detail || 'Apply failed')
        } catch (err: any) {
          setSteps(prev => prev.map((s, idx) => 
            idx === i ? { ...s, status: 'error' as const } : s
          ))
          setError('Toepassen mislukt: ' + err.message)
          setIsConfiguring(false)
          return
        }
      } else {
        await new Promise(r => setTimeout(r, 800))
      }
      
      setSteps(prev => prev.map((s, idx) => 
        idx === i ? { ...s, status: 'success' as const } : s
      ))
    }

    setIsConfiguring(false)
    setIsComplete(true)
  }

  const progress = isConfiguring 
    ? Math.round((currentStepIndex / steps.length) * 100)
    : isComplete ? 100 : 0

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Configuratie Toepassen</h1>
        <p className="text-muted-foreground mt-1">
          Pas de berekende instellingen toe op OBS Studio
        </p>
      </div>

      {!isComplete ? (
        <>
          {/* Waarschuwing */}
          <Card className="card-glass border-amber-500/20">
            <CardContent className="p-5">
              <div className="flex items-start gap-3">
                <Shield className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
                <div>
                  <h3 className="text-sm font-semibold text-foreground mb-1">Veiligheidswaarschuwing</h3>
                  <p className="text-sm text-muted-foreground">
                    Er wordt eerst een automatische backup gemaakt van je huidige OBS-configuratie. 
                    Je kunt altijd terugkeren via de backup-herstelfunctie.
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Configuratiestappen */}
          <Card className="card-glass">
            <CardContent className="p-5">
              <div className="flex items-center justify-between mb-6">
                <h3 className="text-sm font-semibold text-foreground">Configuratiestappen</h3>
                <span className="text-xs text-muted-foreground">
                  {steps.filter(s => s.status === 'success').length} / {steps.length}
                </span>
              </div>
              
              <div className="space-y-2">
                {steps.map((step) => (
                  <div 
                    key={step.id}
                    className={cn(
                      "flex items-center gap-3 px-4 py-3 rounded-lg transition-all duration-300",
                      step.status === 'success' && "bg-emerald-500/5 border border-emerald-500/10",
                      step.status === 'running' && "bg-primary/5 border border-primary/10",
                      step.status === 'pending' && "bg-muted/20 border border-transparent",
                      step.status === 'error' && "bg-red-500/5 border border-red-500/10",
                    )}
                  >
                    {step.status === 'success' && (
                      <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0" />
                    )}
                    {step.status === 'running' && (
                      <RotateCw className="w-5 h-5 text-primary animate-spin flex-shrink-0" />
                    )}
                    {step.status === 'pending' && (
                      <div className="w-5 h-5 rounded-full border-2 border-muted-foreground/20 flex-shrink-0" />
                    )}
                    {step.status === 'error' && (
                      <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
                    )}
                    
                    <div className="flex-1">
                      <p className={cn(
                        "text-sm font-medium",
                        step.status === 'success' && "text-emerald-400",
                        step.status === 'running' && "text-primary",
                        step.status === 'pending' && "text-foreground",
                        step.status === 'error' && "text-red-400",
                      )}>
                        {step.label}
                      </p>
                      <p className="text-xs text-muted-foreground">{step.description}</p>
                    </div>
                    
                    {step.status === 'success' && (
                      <Badge className="bg-emerald-500/10 text-emerald-400 border-emerald-500/20 text-xs">
                        Klaar
                      </Badge>
                    )}
                    {step.status === 'running' && (
                      <Badge className="bg-primary/10 text-primary border-primary/20 text-xs animate-pulse">
        Bezig...
                      </Badge>
                    )}
                  </div>
                ))}
              </div>
              
              {/* Voortgangsbalk */}
              <div className="mt-6">
                <Progress value={progress} className="h-2" />
              </div>
            </CardContent>
          </Card>

          {/* Actieknop */}
          <div className="flex justify-end">
            <Button 
              size="lg" 
              onClick={runConfiguration}
              disabled={isConfiguring}
              className="gradient-primary text-primary-foreground font-semibold disabled:opacity-50"
            >
              {isConfiguring ? (
                <>
                  <RotateCw className="w-4 h-4 mr-2 animate-spin" />
                  Configureren...
                </>
              ) : (
                <>
                  <Save className="w-4 h-4 mr-2" />
                  Configuratie Toepassen
                </>
              )}
            </Button>
          </div>
        </>
      ) : (
        <>
          {/* Succes weergave */}
          <Card className="card-glass border-emerald-500/20">
            <CardContent className="p-10 flex flex-col items-center text-center">
              <div className="w-20 h-20 rounded-full bg-emerald-500/10 border-2 border-emerald-500/20 flex items-center justify-center mb-6">
                <CheckCircle2 className="w-10 h-10 text-emerald-400" />
              </div>
              <h2 className="text-2xl font-bold text-foreground mb-2">
                Configuratie Voltooid!
              </h2>
              <p className="text-muted-foreground max-w-md mb-6">
                Alle instellingen zijn succesvol toegepast op OBS Studio. 
                Start OBS opnieuw om de wijzigingen te laden.
              </p>
              
              <div className="grid grid-cols-2 gap-4 w-full max-w-md mb-6">
                <div className="bg-muted/50 rounded-lg p-4 text-center">
                  <FolderOpen className="w-5 h-5 text-primary mx-auto mb-2" />
                  <p className="text-xs text-muted-foreground">Backup</p>
                  <p className="text-sm font-mono text-foreground">obs-studio-backup-...</p>
                </div>
                <div className="bg-muted/50 rounded-lg p-4 text-center">
                  <FileCheck className="w-5 h-5 text-primary mx-auto mb-2" />
                  <p className="text-xs text-muted-foreground">Profiel</p>
                  <p className="text-sm font-mono text-foreground">Standaard</p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <Button 
                  variant="outline"
                  onClick={() => {
                    setIsComplete(false)
                    setSteps(defaultSteps)
                  }}
                  className="border-border"
                >
                  <RotateCw className="w-4 h-4 mr-2" />
                  Opnieuw
                </Button>
                <Button 
                  onClick={() => navigate('/audio')}
                  className="gradient-primary text-primary-foreground font-semibold"
                >
                  Audio Setup Configureren
                  <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
