import { useNavigate } from 'react-router'
import { 
  Activity, 
  Zap, 
  Settings, 
  Headphones,
  ArrowRight,
  Shield,
  HardDrive,
  Gauge
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

const features = [
  {
    icon: Activity,
    title: 'Systeemscan',
    description: 'Detecteer je CPU, GPU, RAM en beschikbare encoders automatisch.',
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-500/10',
    borderColor: 'border-cyan-500/20',
    path: '/scan'
  },
  {
    icon: Zap,
    title: 'Optimalisatie',
    description: 'Bereken de beste encoder, preset en kwaliteitsinstellingen.',
    color: 'text-amber-400',
    bgColor: 'bg-amber-500/10',
    borderColor: 'border-amber-500/20',
    path: '/optimize'
  },
  {
    icon: Settings,
    title: 'Configuratie',
    description: 'Pas OBS-instellingen automatisch toe met backup.',
    color: 'text-emerald-400',
    bgColor: 'bg-emerald-500/10',
    borderColor: 'border-emerald-500/20',
    path: '/configure'
  },
  {
    icon: Headphones,
    title: 'Audio Setup',
    description: 'Configureer meerdere audiosporen voor flexibele opnames.',
    color: 'text-violet-400',
    bgColor: 'bg-violet-500/10',
    borderColor: 'border-violet-500/20',
    path: '/audio'
  }
]

const stats = [
  { label: 'Hardware-profielen', value: '6', icon: HardDrive },
  { label: 'Encoder-types', value: '10+', icon: Gauge },
  { label: 'Audio-sporen', value: '6', icon: Headphones },
  { label: 'Veiligheidsbackups', value: 'Auto', icon: Shield },
]

export default function Home() {
  const navigate = useNavigate()

  return (
    <div className="space-y-8 animate-fade-in">
      {/* Hero sectie */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-card via-card to-background border border-border p-10">
        <div className="absolute top-0 right-0 w-96 h-96 bg-primary/5 rounded-full blur-3xl -translate-y-1/2 translate-x-1/2" />
        <div className="absolute bottom-0 left-0 w-64 h-64 bg-accent/5 rounded-full blur-3xl translate-y-1/2 -translate-x-1/2" />
        
        <div className="relative z-10">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-2 h-8 gradient-primary rounded-full" />
            <span className="text-sm font-medium text-muted-foreground uppercase tracking-wider">
              OBS 4K Optimizer v1.0.0
            </span>
          </div>
          
          <h1 className="text-4xl font-bold mb-3">
            <span className="text-gradient">Automatische 4K</span>
            <br />
            <span className="text-foreground">Opname Configuratie</span>
          </h1>
          
          <p className="text-muted-foreground max-w-xl text-lg leading-relaxed mb-8">
            Deze tool scant je hardware, berekent optimale OBS-instellingen voor 
            stottervrije 4K-opnamen, en configureert meerdere audiosporen 
            zodat jij je kunt focussen op content maken.
          </p>
          
          <div className="flex items-center gap-4">
            <Button 
              size="lg" 
              onClick={() => navigate('/scan')}
              className="gradient-primary hover:opacity-90 text-primary-foreground font-semibold px-6"
            >
              <Activity className="w-4 h-4 mr-2" />
              Start Systeemscan
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
            <Button 
              variant="outline" 
              size="lg"
              onClick={() => navigate('/audio')}
              className="border-border hover:bg-secondary"
            >
              <Headphones className="w-4 h-4 mr-2" />
              Audio Setup
            </Button>
          </div>
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4">
        {stats.map((stat) => {
          const Icon = stat.icon
          return (
            <Card key={stat.label} className="card-glass">
              <CardContent className="p-5 flex items-center gap-4">
                <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center">
                  <Icon className="w-5 h-5 text-primary" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-foreground">{stat.value}</p>
                  <p className="text-xs text-muted-foreground">{stat.label}</p>
                </div>
              </CardContent>
            </Card>
          )
        })}
      </div>

      {/* Feature cards */}
      <div>
        <h2 className="text-lg font-semibold mb-4 text-foreground">Workflow</h2>
        <div className="grid grid-cols-2 gap-4">
          {features.map((feature, index) => {
            const Icon = feature.icon
            return (
              <Card 
                key={feature.title}
                className={`group cursor-pointer card-glass hover:border-primary/30 transition-all duration-300 animate-slide-in`}
                style={{ animationDelay: `${index * 100}ms` }}
                onClick={() => navigate(feature.path)}
              >
                <CardContent className="p-6">
                  <div className="flex items-start justify-between mb-4">
                    <div className={`w-12 h-12 rounded-xl ${feature.bgColor} ${feature.borderColor} border flex items-center justify-center`}>
                      <Icon className={`w-6 h-6 ${feature.color}`} />
                    </div>
                    <span className="text-xs font-mono text-muted-foreground bg-muted px-2 py-0.5 rounded">
                      Stap {index + 1}
                    </span>
                  </div>
                  <h3 className="text-lg font-semibold text-foreground mb-2 group-hover:text-primary transition-colors">
                    {feature.title}
                  </h3>
                  <p className="text-sm text-muted-foreground leading-relaxed">
                    {feature.description}
                  </p>
                  <div className="mt-4 flex items-center text-sm text-primary opacity-0 group-hover:opacity-100 transition-opacity">
                    <span className="font-medium">Open</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1" />
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      </div>

      {/* Hardware-profielen */}
      <Card className="card-glass">
        <CardContent className="p-6">
          <h2 className="text-lg font-semibold mb-4 text-foreground">Ondersteunde Hardware-profielen</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">Profiel</th>
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">GPU</th>
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">RAM</th>
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">Resolutie</th>
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">FPS</th>
                  <th className="text-left py-2 px-3 text-muted-foreground font-medium">Encoder</th>
                </tr>
              </thead>
              <tbody className="text-foreground">
                <tr className="border-b border-border/50">
                  <td className="py-2.5 px-3 font-medium text-cyan-400">Ultra</td>
                  <td className="py-2.5 px-3">RTX 4080/4090</td>
                  <td className="py-2.5 px-3">32GB+</td>
                  <td className="py-2.5 px-3">4K UHD</td>
                  <td className="py-2.5 px-3">60</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-cyan-500/10 rounded text-cyan-400 text-xs">NVENC HEVC</span></td>
                </tr>
                <tr className="border-b border-border/50">
                  <td className="py-2.5 px-3 font-medium text-emerald-400">High</td>
                  <td className="py-2.5 px-3">RTX 3070-4070</td>
                  <td className="py-2.5 px-3">16GB+</td>
                  <td className="py-2.5 px-3">4K UHD</td>
                  <td className="py-2.5 px-3">60</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-emerald-500/10 rounded text-emerald-400 text-xs">NVENC H.264</span></td>
                </tr>
                <tr className="border-b border-border/50">
                  <td className="py-2.5 px-3 font-medium text-amber-400">Medium</td>
                  <td className="py-2.5 px-3">RTX 3060, RX 6700+</td>
                  <td className="py-2.5 px-3">16GB</td>
                  <td className="py-2.5 px-3">4K UHD</td>
                  <td className="py-2.5 px-3">60</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-amber-500/10 rounded text-amber-400 text-xs">NVENC H.264</span></td>
                </tr>
                <tr className="border-b border-border/50">
                  <td className="py-2.5 px-3 font-medium text-orange-400">Low</td>
                  <td className="py-2.5 px-3">GTX 1660, RTX 3050</td>
                  <td className="py-2.5 px-3">8GB+</td>
                  <td className="py-2.5 px-3">4K UHD</td>
                  <td className="py-2.5 px-3">30</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-orange-500/10 rounded text-orange-400 text-xs">NVENC H.264</span></td>
                </tr>
                <tr className="border-b border-border/50">
                  <td className="py-2.5 px-3 font-medium text-violet-400">iGPU</td>
                  <td className="py-2.5 px-3">Intel UHD/Xe, AMD Vega</td>
                  <td className="py-2.5 px-3">8GB+</td>
                  <td className="py-2.5 px-3">1440p</td>
                  <td className="py-2.5 px-3">30</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-violet-500/10 rounded text-violet-400 text-xs">Quick Sync</span></td>
                </tr>
                <tr>
                  <td className="py-2.5 px-3 font-medium text-rose-400">Software</td>
                  <td className="py-2.5 px-3">Geen GPU</td>
                  <td className="py-2.5 px-3">8GB+</td>
                  <td className="py-2.5 px-3">1080p</td>
                  <td className="py-2.5 px-3">30</td>
                  <td className="py-2.5 px-3"><span className="px-2 py-0.5 bg-rose-500/10 rounded text-rose-400 text-xs">x264</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
