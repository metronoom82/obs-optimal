import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router'
import { 
  Monitor, 
  Headphones,
  Settings,
  ArrowRight,
  CheckCircle2,
  HardDrive,
  Video,
  Sliders
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import type { OptimizedSettings, SystemScan } from '@/types'
import { useLocation } from 'react-router'

const profileColors: Record<string, string> = {
  ultra: 'bg-cyan-500/10 text-cyan-400 border-cyan-500/20',
  high: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20',
  medium: 'bg-amber-500/10 text-amber-400 border-amber-500/20',
  low: 'bg-orange-500/10 text-orange-400 border-orange-500/20',
  igpu: 'bg-violet-500/10 text-violet-400 border-violet-500/20',
  software: 'bg-rose-500/10 text-rose-400 border-rose-500/20',
}

export default function Optimize() {
  const navigate = useNavigate()
  const location = useLocation()
  const scanResult = location.state?.scanResult as SystemScan | undefined
  const [settings, setSettings] = useState<OptimizedSettings | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)

  useEffect(() => {
    if (!scanResult) {
      setError('Geen scan data. Voer eerst een systeemscan uit.')
      return
    }
    const optimize = async () => {
      setLoading(true)
      try {
        const res = await fetch('http://localhost:8090/api/optimize', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({scan_result: scanResult})
        })
        const data = await res.json()
        if (!res.ok) throw new Error(data.detail || 'Optimize failed')
        setSettings(data)
      } catch (err: any) {
        setError('Optimalisatie mislukt: ' + err.message)
      } finally {
        setLoading(false)
      }
    }
    optimize()
  }, [scanResult])

  if (loading) return <div className="text-center py-20 text-muted-foreground">Berekenen optimale instellingen...</div>
  if (error) return <div className="text-center py-20 text-red-400">{error}</div>
  if (!settings) return null

  const handleApply = () => {
    navigate('/configure', { state: { settings } })
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Optimalisatie</h1>
        <p className="text-muted-foreground mt-1">
          Berekende instellingen op basis van je hardware-scan
        </p>
      </div>

      {/* Profiel-badge */}
      <div className="flex items-center gap-4">
        <Badge className={`${profileColors[settings.profile.level]} font-bold px-4 py-1.5 text-sm border`}>
          {settings.profile.level.toUpperCase()} PROFIEL
        </Badge>
        <span className="text-sm text-muted-foreground">
          {settings.profile.description}
        </span>
      </div>

      {/* Video & Encoder cards */}
      <div className="grid grid-cols-2 gap-4">
        {/* Video-instellingen */}
        <Card className="card-glass">
          <CardContent className="p-5">
            <div className="flex items-center gap-3 mb-5">
              <div className="w-9 h-9 rounded-lg bg-cyan-500/10 flex items-center justify-center">
                <Video className="w-4.5 h-4.5 text-cyan-400" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-foreground">Video</h3>
                <p className="text-xs text-muted-foreground">Resolutie & Framerate</p>
              </div>
            </div>
            
            <div className="space-y-3">
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">Basisresolutie</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.video.base_res}</span>
              </div>
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">Outputresolutie</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.video.output_res}</span>
              </div>
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">FPS</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.video.fps}</span>
              </div>
              <div className="flex justify-between items-center py-2">
                <span className="text-sm text-muted-foreground">Schaalfilter</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.video.downscale_filter}</span>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Encoder-instellingen */}
        <Card className="card-glass">
          <CardContent className="p-5">
            <div className="flex items-center gap-3 mb-5">
              <div className="w-9 h-9 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                <Monitor className="w-4.5 h-4.5 text-emerald-400" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-foreground">Encoder</h3>
                <p className="text-xs text-muted-foreground">Compressie & Kwaliteit</p>
              </div>
            </div>
            
            <div className="space-y-3">
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">Encoder</span>
                <Badge className="bg-emerald-500/10 text-emerald-400 border-emerald-500/20 text-xs">
                  {settings.output.encoder}
                </Badge>
              </div>
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">Rate Control</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.output.rate_control}</span>
              </div>
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">CQP</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.output.cqp}</span>
              </div>
              <div className="flex justify-between items-center py-2 border-b border-border/50">
                <span className="text-sm text-muted-foreground">Preset</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.output.preset}</span>
              </div>
              <div className="flex justify-between items-center py-2">
                <span className="text-sm text-muted-foreground">Profiel</span>
                <span className="text-sm font-mono font-medium text-foreground">{settings.output.profile}</span>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Audio-instellingen */}
      <Card className="card-glass">
        <CardContent className="p-5">
          <div className="flex items-center gap-3 mb-5">
            <div className="w-9 h-9 rounded-lg bg-violet-500/10 flex items-center justify-center">
              <Headphones className="w-4.5 h-4.5 text-violet-400" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-foreground">Audio</h3>
              <p className="text-xs text-muted-foreground">Sporen & Sample Rate</p>
            </div>
          </div>
          
          <div className="grid grid-cols-3 gap-4">
            <div className="bg-muted/50 rounded-lg p-3">
              <p className="text-xs text-muted-foreground mb-1">Sample Rate</p>
              <p className="text-sm font-mono font-medium text-foreground">{settings.audio.sample_rate / 1000} kHz</p>
            </div>
            <div className="bg-muted/50 rounded-lg p-3">
              <p className="text-xs text-muted-foreground mb-1">Kanalen</p>
              <p className="text-sm font-mono font-medium text-foreground">{settings.audio.channels === 2 ? 'Stereo' : settings.audio.channels + '.0'}</p>
            </div>
            <div className="bg-muted/50 rounded-lg p-3">
              <p className="text-xs text-muted-foreground mb-1">Audio-sporen</p>
              <p className="text-sm font-mono font-medium text-foreground">{settings.audio.num_tracks}</p>
            </div>
          </div>
          
          <div className="mt-4 flex flex-wrap gap-2">
            {settings.audio.track_names.map((name, i) => (
              <div key={i} className="flex items-center gap-2 bg-violet-500/5 rounded-lg px-3 py-1.5 border border-violet-500/10">
                <span className="text-xs text-violet-400 font-mono">T{i + 1}</span>
                <span className="text-sm text-foreground">{name}</span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Geschatte bestandsgrootte */}
      <Card className="card-glass border-amber-500/20">
        <CardContent className="p-5">
          <div className="flex items-center gap-3">
            <HardDrive className="w-5 h-5 text-amber-400" />
            <div>
              <p className="text-sm font-medium text-foreground">
                Geschatte bestandsgrootte: ~{settings.estimated_size_gb_per_hour} GB per uur
              </p>
              <p className="text-xs text-muted-foreground">
                Afhankelijk van content-complexiteit. Hoge beweging = grotere bestanden.
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Geavanceerde opties */}
      <Card className="card-glass">
        <CardContent className="p-5">
          <button 
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
          >
            <Sliders className="w-4 h-4" />
            <span>Geavanceerde opties</span>
          </button>
          
          {showAdvanced && (
            <div className="mt-4 pt-4 border-t border-border/50 space-y-3 text-sm text-muted-foreground">
              <p>Deze instellingen zijn geoptimaliseerd voor jouw hardware. Wijziging wordt niet aanbevolen.</p>
              <div className="grid grid-cols-2 gap-4">
                <div className="bg-muted/50 rounded-lg p-3">
                  <p className="text-xs text-muted-foreground mb-1">Keyframe-interval</p>
                  <p className="font-mono text-foreground">{settings.output.keyint} seconden</p>
                </div>
                <div className="bg-muted/50 rounded-lg p-3">
                  <p className="text-xs text-muted-foreground mb-1">Container-formaat</p>
                  <p className="font-mono text-foreground">{settings.output.format.toUpperCase()}</p>
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Actieknoppen */}
      <div className="flex justify-between items-center">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>Instellingen gevalideerd</span>
        </div>
        <Button 
          size="lg" 
          onClick={handleApply}
          className="gradient-primary text-primary-foreground font-semibold"
        >
          <Settings className="w-4 h-4 mr-2" />
          Toepassen op OBS
          <ArrowRight className="w-4 h-4 ml-2" />
        </Button>
      </div>
    </div>
  )
}
