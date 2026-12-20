import { useState } from 'react'
import { useNavigate } from 'react-router'
import { 
  Activity, 
  Cpu, 
  Monitor,
  CheckCircle2,
  ArrowRight,
  RotateCw,
  Zap,
  MemoryStick,
  LayoutTemplate
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import type { SystemScan } from '@/types'

const scanSteps = [
  { id: 'cpu', label: 'CPU-detectie', icon: Cpu },
  { id: 'ram', label: 'RAM-detectie', icon: MemoryStick },
  { id: 'gpu', label: 'GPU-detectie', icon: Monitor },
  { id: 'os', label: 'OS-detectie', icon: LayoutTemplate },
  { id: 'encoders', label: 'Encoder-scan', icon: Zap },
  { id: 'obs', label: 'OBS-detectie', icon: Activity },
]

export default function Scan() {
  const navigate = useNavigate()
  const [isScanning, setIsScanning] = useState(false)
  const [scanProgress, setScanProgress] = useState(0)
  const [currentStep, setCurrentStep] = useState(0)
  const [scanResult, setScanResult] = useState<SystemScan | null>(null)

  const runScan = async () => {
    setIsScanning(true)
    setScanProgress(0)
    setScanResult(null)
    setCurrentStep(0)

    try {
      // Progress simulatie tijdens echte scan
      const progressInterval = setInterval(() => {
        setCurrentStep(prev => {
          const next = prev < scanSteps.length ? prev + 1 : prev
          setScanProgress(Math.round((next / scanSteps.length) * 90))
          return next
        })
      }, 700)

      const res = await fetch('http://localhost:8090/api/scan')
      clearInterval(progressInterval)
      const data = await res.json()
      
      if (!res.ok) throw new Error(data.detail || 'Scan failed')
      
      setScanResult(data)
      setScanProgress(100)
      setCurrentStep(scanSteps.length)
    } catch (err: any) {
      console.error('Scan error:', err)
      alert('Scan mislukt: ' + err.message + '\n\nStart de API server:\npython -m obs_4k_optimizer.api_server')
    } finally {
      setIsScanning(false)
    }
  }

  const resetScan = () => {
    setScanResult(null)
    setScanProgress(0)
    setCurrentStep(0)
  }

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Systeemscan</h1>
          <p className="text-muted-foreground mt-1">
            Scan je hardware voor optimale OBS-configuratie
          </p>
        </div>
        {scanResult && (
          <Button variant="outline" onClick={resetScan} className="border-border">
            <RotateCw className="w-4 h-4 mr-2" />
            Opnieuw scannen
          </Button>
        )}
      </div>

      {/* Scan knop of voortgang */}
      {!scanResult && (
        <Card className="card-glass">
          <CardContent className="p-10 flex flex-col items-center justify-center text-center">
            {!isScanning ? (
              <>
                <div className="w-20 h-20 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center mb-6">
                  <Activity className="w-10 h-10 text-primary" />
                </div>
                <h2 className="text-xl font-semibold text-foreground mb-2">
                  Start Hardware-scan
                </h2>
                <p className="text-muted-foreground max-w-md mb-6">
                  De tool detecteert automatisch je CPU, GPU, RAM, beschikbare encoders 
                  en OBS-installatie om het beste profiel te bepalen.
                </p>
                <Button 
                  size="lg" 
                  onClick={runScan}
                  className="gradient-primary text-primary-foreground font-semibold"
                >
                  <Activity className="w-4 h-4 mr-2" />
                  Scan Starten
                </Button>
              </>
            ) : (
              <div className="w-full max-w-lg">
                <div className="w-20 h-20 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center mb-6 mx-auto relative overflow-hidden">
                  <RotateCw className="w-10 h-10 text-primary animate-spin" />
                  <div className="absolute inset-0 scan-line opacity-30" />
                </div>
                <h2 className="text-xl font-semibold text-foreground mb-2">
                  Hardware scannen...
                </h2>
                
                {/* Voortgangsstappen */}
                <div className="mt-6 space-y-2">
                  {scanSteps.map((step, index) => {
                    const Icon = step.icon
                    const isComplete = index < currentStep
                    const isActive = index === currentStep
                    
                    return (
                      <div 
                        key={step.id}
                        className={cn(
                          "flex items-center gap-3 px-4 py-2.5 rounded-lg transition-all duration-300",
                          isComplete && "bg-emerald-500/10 border border-emerald-500/20",
                          isActive && "bg-primary/10 border border-primary/20",
                          !isComplete && !isActive && "bg-muted/30 border border-transparent"
                        )}
                      >
                        {isComplete ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                        ) : (
                          <Icon className={cn(
                            "w-4 h-4 flex-shrink-0",
                            isActive ? "text-primary" : "text-muted-foreground"
                          )} />
                        )}
                        <span className={cn(
                          "text-sm",
                          isComplete && "text-emerald-400",
                          isActive && "text-primary font-medium",
                          !isComplete && !isActive && "text-muted-foreground"
                        )}>
                          {step.label}
                        </span>
                        {isActive && (
                          <RotateCw className="w-3 h-3 text-primary animate-spin ml-auto" />
                        )}
                      </div>
                    )
                  })}
                </div>
                
                <div className="mt-6">
                  <div className="flex justify-between text-xs mb-1.5">
                    <span className="text-muted-foreground">Voortgang</span>
                    <span className="text-primary font-medium">{scanProgress}%</span>
                  </div>
                  <Progress value={scanProgress} className="h-2" />
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Scan resultaten */}
      {scanResult && (
        <div className="space-y-4 animate-slide-in">
          {/* Profiel-badge */}
          <div className="flex items-center gap-3">
            <Badge className="gradient-primary text-primary-foreground font-bold px-3 py-1 text-sm">
              {scanResult.profile.toUpperCase()} PROFIEL
            </Badge>
            <span className="text-sm text-muted-foreground">
              RTX 4080, 32GB RAM — 4K@60 NVENC H.264
            </span>
          </div>

          {/* Hardware grid */}
          <div className="grid grid-cols-2 gap-4">
            {/* CPU */}
            <Card className="card-glass">
              <CardContent className="p-5">
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-9 h-9 rounded-lg bg-cyan-500/10 flex items-center justify-center">
                    <Cpu className="w-4.5 h-4.5 text-cyan-400" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-foreground">Processor</h3>
                    <p className="text-xs text-muted-foreground">CPU</p>
                  </div>
                </div>
                <p className="text-sm text-foreground font-medium mb-3">{scanResult.cpu.name}</p>
                <div className="grid grid-cols-3 gap-3 text-xs">
                  <div className="bg-muted/50 rounded-lg p-2 text-center">
                    <p className="text-muted-foreground mb-0.5">Cores</p>
                    <p className="font-semibold text-foreground">{scanResult.cpu.physical_cores}</p>
                  </div>
                  <div className="bg-muted/50 rounded-lg p-2 text-center">
                    <p className="text-muted-foreground mb-0.5">Threads</p>
                    <p className="font-semibold text-foreground">{scanResult.cpu.logical_cores}</p>
                  </div>
                  <div className="bg-muted/50 rounded-lg p-2 text-center">
                    <p className="text-muted-foreground mb-0.5">Freq</p>
                    <p className="font-semibold text-foreground">{scanResult.cpu.max_frequency_mhz} MHz</p>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* RAM */}
            <Card className="card-glass">
              <CardContent className="p-5">
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-9 h-9 rounded-lg bg-violet-500/10 flex items-center justify-center">
                    <MemoryStick className="w-4.5 h-4.5 text-violet-400" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-foreground">Geheugen</h3>
                    <p className="text-xs text-muted-foreground">RAM</p>
                  </div>
                </div>
                <div className="mb-3">
                  <div className="flex justify-between text-sm mb-1">
                    <span className="font-medium text-foreground">{scanResult.ram.used_gb} GB gebruikt</span>
                    <span className="text-muted-foreground">van {scanResult.ram.total_gb} GB</span>
                  </div>
                  <div className="w-full h-2 bg-muted rounded-full overflow-hidden">
                    <div 
                      className="h-full bg-violet-500 rounded-full transition-all"
                      style={{ width: `${scanResult.ram.used_percent}%` }}
                    />
                  </div>
                </div>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                  <span>{scanResult.ram.available_gb} GB vrij — Geschikt voor 4K</span>
                </div>
              </CardContent>
            </Card>

            {/* GPU */}
            <Card className="card-glass">
              <CardContent className="p-5">
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-9 h-9 rounded-lg bg-emerald-500/10 flex items-center justify-center">
                    <Monitor className="w-4.5 h-4.5 text-emerald-400" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-foreground">Grafische Kaart</h3>
                    <p className="text-xs text-muted-foreground">GPU</p>
                  </div>
                </div>
                {scanResult.gpus.map((gpu, i) => (
                  <div key={i}>
                    <p className="text-sm text-foreground font-medium mb-2">{gpu.name}</p>
                    <div className="grid grid-cols-2 gap-3 text-xs">
                      <div className="bg-muted/50 rounded-lg p-2">
                        <p className="text-muted-foreground mb-0.5">VRAM</p>
                        <p className="font-semibold text-foreground">{(gpu.vram_mb / 1024).toFixed(1)} GB</p>
                      </div>
                      <div className="bg-muted/50 rounded-lg p-2">
                        <p className="text-muted-foreground mb-0.5">Driver</p>
                        <p className="font-semibold text-foreground">{gpu.driver_version}</p>
                      </div>
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            {/* OS */}
            <Card className="card-glass">
              <CardContent className="p-5">
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-9 h-9 rounded-lg bg-blue-500/10 flex items-center justify-center">
                    <LayoutTemplate className="w-4.5 h-4.5 text-blue-400" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-foreground">Besturingssysteem</h3>
                    <p className="text-xs text-muted-foreground">OS</p>
                  </div>
                </div>
                <p className="text-sm text-foreground font-medium mb-3">{scanResult.os.name}</p>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="bg-muted/50 rounded-lg p-2">
                    <p className="text-muted-foreground mb-0.5">Build</p>
                    <p className="font-semibold text-foreground">{scanResult.os.build}</p>
                  </div>
                  <div className="bg-muted/50 rounded-lg p-2">
                    <p className="text-muted-foreground mb-0.5">Architectuur</p>
                    <p className="font-semibold text-foreground">{scanResult.cpu.architecture}</p>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Encoders & Codecs */}
          <div className="grid grid-cols-2 gap-4">
            <Card className="card-glass">
              <CardContent className="p-5">
                <h3 className="text-sm font-semibold text-foreground mb-3">Beschikbare Encoders</h3>
                <div className="flex flex-wrap gap-2">
                  {scanResult.encoders.map(enc => (
                    <Badge 
                      key={enc} 
                      variant="secondary"
                      className={cn(
                        "text-xs",
                        enc.includes("nvenc") && "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
                        enc.includes("amf") && "bg-amber-500/10 text-amber-400 border-amber-500/20",
                        enc.includes("qsv") && "bg-blue-500/10 text-blue-400 border-blue-500/20",
                        enc === "x264" && "bg-rose-500/10 text-rose-400 border-rose-500/20",
                      )}
                    >
                      {enc}
                    </Badge>
                  ))}
                </div>
              </CardContent>
            </Card>

            <Card className="card-glass">
              <CardContent className="p-5">
                <h3 className="text-sm font-semibold text-foreground mb-3">Codec-ondersteuning</h3>
                <div className="space-y-2">
                  {Object.entries(scanResult.codecs).map(([codec, support]) => (
                    <div key={codec} className="flex items-center justify-between text-sm">
                      <span className="text-foreground font-medium uppercase">{codec}</span>
                      <div className="flex items-center gap-2">
                        {support.encode ? (
                          <Badge className="bg-emerald-500/10 text-emerald-400 border-emerald-500/20 text-xs">Encode</Badge>
                        ) : (
                          <Badge variant="outline" className="text-xs opacity-50">Encode</Badge>
                        )}
                        {support.decode ? (
                          <Badge className="bg-blue-500/10 text-blue-400 border-blue-500/20 text-xs">Decode</Badge>
                        ) : (
                          <Badge variant="outline" className="text-xs opacity-50">Decode</Badge>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* OBS status */}
          <Card className="card-glass border-emerald-500/20">
            <CardContent className="p-5">
              <div className="flex items-center gap-3">
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
                <div>
                  <p className="text-sm font-medium text-foreground">OBS Studio gedetecteerd</p>
                  <p className="text-xs text-muted-foreground">
                    Versie {scanResult.obs_version} — {scanResult.obs_installation}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Actieknop */}
          <div className="flex justify-end">
            <Button 
              size="lg" 
              onClick={() => navigate('/optimize')}
              className="gradient-primary text-primary-foreground font-semibold"
            >
              <Zap className="w-4 h-4 mr-2" />
              Doorgaan naar Optimalisatie
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
