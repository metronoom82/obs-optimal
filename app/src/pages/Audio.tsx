import { useState } from 'react'
import { useNavigate } from 'react-router'
import { 
  Mic,
  Volume2,
  Layers,
  ArrowRight,
  CheckCircle2,
  Info,
  ExternalLink,
  Play,
  Music
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

interface AudioTrack {
  id: number
  name: string
  description: string
  icon: typeof Mic
  color: string
  bgColor: string
  sources: string[]
  active: boolean
}

const defaultTracks: AudioTrack[] = [
  {
    id: 1,
    name: 'Microfoon',
    description: 'Alleen je stem/microfoon-audio',
    icon: Mic,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-500/10',
    sources: ['Microfoon'],
    active: true,
  },
  {
    id: 2,
    name: 'Systeemgeluid',
    description: 'Alleen desktop/game-audio',
    icon: Volume2,
    color: 'text-amber-400',
    bgColor: 'bg-amber-500/10',
    sources: ['Desktop Audio'],
    active: true,
  },
  {
    id: 3,
    name: 'Mix',
    description: 'Combinatie van alle bronnen',
    icon: Layers,
    color: 'text-emerald-400',
    bgColor: 'bg-emerald-500/10',
    sources: ['Microfoon', 'Desktop Audio'],
    active: true,
  },
]

export default function Audio() {
  const navigate = useNavigate()
  const [tracks, setTracks] = useState<AudioTrack[]>(defaultTracks)
  const [showGuide, setShowGuide] = useState(true)

  const toggleTrack = (id: number) => {
    setTracks(prev => prev.map(t => 
      t.id === id ? { ...t, active: !t.active } : t
    ))
  }

  const activeTracks = tracks.filter(t => t.active)

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Audio Setup</h1>
        <p className="text-muted-foreground mt-1">
          Configureer meerdere audiosporen voor flexibele post-productie
        </p>
      </div>

      {/* Intro */}
      <Card className="card-glass border-violet-500/20">
        <CardContent className="p-5">
          <div className="flex items-start gap-3">
            <Info className="w-5 h-5 text-violet-400 flex-shrink-0 mt-0.5" />
            <div>
              <h3 className="text-sm font-semibold text-foreground mb-1">Waarom meerdere audiosporen?</h3>
              <p className="text-sm text-muted-foreground">
                Met aparte audiosporen kun je achteraf in je video-editor kiezen of je 
                wel of niet te horen bent. Handig als je onverwacht iets zegt dat je 
                niet in de video wilt, of als je alleen de game-audio wilt gebruiken.
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Track-configuratie */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-foreground">Audiosporen</h2>
          <Badge className="bg-violet-500/10 text-violet-400 border-violet-500/20">
            {activeTracks.length} / 6 actief
          </Badge>
        </div>
        
        <div className="space-y-3">
          {tracks.map((track) => {
            const Icon = track.icon
            return (
              <Card 
                key={track.id}
                className={cn(
                  "card-glass transition-all duration-300",
                  track.active ? "border-violet-500/20" : "opacity-60"
                )}
              >
                <CardContent className="p-5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-4">
                      <div className={cn(
                        "w-10 h-10 rounded-xl flex items-center justify-center",
                        track.bgColor
                      )}>
                        <Icon className={cn("w-5 h-5", track.color)} />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-mono text-muted-foreground">T{track.id}</span>
                          <h3 className="text-base font-semibold text-foreground">{track.name}</h3>
                        </div>
                        <p className="text-sm text-muted-foreground">{track.description}</p>
                        <div className="flex items-center gap-2 mt-1.5">
                          {track.sources.map(source => (
                            <Badge 
                              key={source}
                              variant="outline" 
                              className="text-xs bg-muted/30"
                            >
                              {source}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    </div>
                    
                    <Switch 
                      checked={track.active}
                      onCheckedChange={() => toggleTrack(track.id)}
                    />
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      </div>

      {/* Editor-compatibiliteit */}
      <Card className="card-glass">
        <CardContent className="p-5">
          <h3 className="text-sm font-semibold text-foreground mb-4">Compatibiliteit</h3>
          <div className="grid grid-cols-4 gap-3">
            {[
              { name: 'VLC', support: 'Volledig' },
              { name: 'DaVinci Resolve', support: 'Volledig' },
              { name: 'Premiere Pro', support: 'Volledig' },
              { name: 'MKVToolNix', support: 'Volledig' },
            ].map(editor => (
              <div key={editor.name} className="bg-muted/50 rounded-lg p-3 text-center">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 mx-auto mb-1" />
                <p className="text-sm font-medium text-foreground">{editor.name}</p>
                <p className="text-xs text-muted-foreground">{editor.support}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Handmatige instructies */}
      <Card className="card-glass">
        <CardContent className="p-5">
          <button 
            onClick={() => setShowGuide(!showGuide)}
            className="flex items-center gap-2 text-sm font-semibold text-foreground hover:text-primary transition-colors mb-4"
          >
            <ExternalLink className="w-4 h-4" />
            Handmatige configuratie in OBS
          </button>
          
          {showGuide && (
            <div className="space-y-4 pt-4 border-t border-border/50">
              <div className="flex items-start gap-3">
                <div className="w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <span className="text-xs font-bold text-primary">1</span>
                </div>
                <p className="text-sm text-muted-foreground">
                  Open <strong className="text-foreground">OBS Studio</strong>
                </p>
              </div>
              
              <div className="flex items-start gap-3">
                <div className="w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <span className="text-xs font-bold text-primary">2</span>
                </div>
                <p className="text-sm text-muted-foreground">
                  Ga naar <strong className="text-foreground">Bewerken &gt; Geavanceerde audio-eigenschappen</strong>
                  <br />
                  <span className="text-xs">(of druk op Ctrl + Shift + A)</span>
                </p>
              </div>
              
              <div className="flex items-start gap-3">
                <div className="w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <span className="text-xs font-bold text-primary">3</span>
                </div>
                <div className="text-sm text-muted-foreground">
                  <p className="mb-2">Configureer je <strong className="text-foreground">Microfoon-bron</strong>:</p>
                  <div className="flex items-center gap-2 ml-4">
                    <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                    <span>Vink <strong className="text-foreground">Track 1</strong> (Microfoon) AAN</span>
                  </div>
                  <div className="flex items-center gap-2 ml-4">
                    <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                    <span>Vink <strong className="text-foreground">Track 3</strong> (Mix) AAN</span>
                  </div>
                </div>
              </div>
              
              <div className="flex items-start gap-3">
                <div className="w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <span className="text-xs font-bold text-primary">4</span>
                </div>
                <div className="text-sm text-muted-foreground">
                  <p className="mb-2">Configureer <strong className="text-foreground">Desktop Audio</strong>:</p>
                  <div className="flex items-center gap-2 ml-4">
                    <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                    <span>Vink <strong className="text-foreground">Track 2</strong> (Systeemgeluid) AAN</span>
                  </div>
                  <div className="flex items-center gap-2 ml-4">
                    <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                    <span>Vink <strong className="text-foreground">Track 3</strong> (Mix) AAN</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2 p-3 bg-emerald-500/5 rounded-lg border border-emerald-500/10">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                <p className="text-sm text-foreground">
                  Resultaat: Spoor 1 = alleen microfoon, Spoor 2 = alleen systeemgeluid, Spoor 3 = mix
                </p>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Tips */}
      <div className="grid grid-cols-2 gap-4">
        <Card className="card-glass border-amber-500/20">
          <CardContent className="p-5">
            <div className="flex items-center gap-3 mb-2">
              <Music className="w-4 h-4 text-amber-400" />
              <h4 className="text-sm font-semibold text-foreground">MKV-formaat</h4>
            </div>
            <p className="text-xs text-muted-foreground">
              We gebruiken MKV in plaats van MP4 voor betere ondersteuning van meerdere audiosporen 
              en grotere bestanden ({'>'}4GB).
            </p>
          </CardContent>
        </Card>
        <Card className="card-glass border-blue-500/20">
          <CardContent className="p-5">
            <div className="flex items-center gap-3 mb-2">
              <Play className="w-4 h-4 text-blue-400" />
              <h4 className="text-sm font-semibold text-foreground">Afspelen in VLC</h4>
            </div>
            <p className="text-xs text-muted-foreground">
              In VLC: Extra &gt; Audio &gt; Audiospoor om te wisselen tussen sporen.
              In editors: Importeer het MKV-bestand en kies het gewenste spoor.
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Klaar-knop */}
      <div className="flex justify-between items-center pt-4">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          <span>{activeTracks.length} sporen geconfigureerd</span>
        </div>
        <Button 
          size="lg" 
          onClick={() => navigate('/')}
          className="gradient-primary text-primary-foreground font-semibold"
        >
          <CheckCircle2 className="w-4 h-4 mr-2" />
          Afronden
          <ArrowRight className="w-4 h-4 ml-2" />
        </Button>
      </div>
    </div>
  )
}
