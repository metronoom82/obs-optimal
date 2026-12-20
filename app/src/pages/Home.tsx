import { useNavigate } from 'react-router';
import { Activity, Zap, Settings, Headphones, ShieldCheck, ArrowRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useApp } from '@/hooks/useApp';

const profiles = [
  { name: 'ultra', label: 'Ultra', target: '4K @ 60 FPS', codec: 'HEVC / H.264 hardware', size: 'ca. 16–25 GB/uur', forWhom: 'High-end GPU (bijv. RTX 4080/4090, RX 7900)' },
  { name: 'high', label: 'High', target: '4K @ 60 FPS', codec: 'H.264 hardware (NVENC/AMF/QSV)', size: 'ca. 20–28 GB/uur', forWhom: 'Krachtige dedicated GPU' },
  { name: 'medium', label: 'Medium', target: '4K @ 60 FPS', codec: 'H.264 hardware', size: 'ca. 18–26 GB/uur', forWhom: 'Mainstream dedicated GPU (bijv. RTX 3060/4060)' },
  { name: 'low', label: 'Low', target: '4K @ 30 FPS', codec: 'H.264 hardware', size: 'ca. 8–13 GB/uur', forWhom: 'Lichtere dedicated GPU (bv. RTX 2060/3050)' },
  { name: 'igpu', label: 'iGPU', target: '1440p @ 30 FPS (4K canvas)', codec: 'Intel QuickSync (H.264 ICQ)', size: 'ca. 10–14 GB/uur', forWhom: 'Geïntegreerde Intel-grafische chip' },
  { name: 'software', label: 'Software', target: '1080p @ 30 FPS', codec: 'x264 (CRF, CPU)', size: 'ca. 3–6 GB/uur', forWhom: 'Geen geschikte GPU beschikbaar' },
];

export default function Home() {
  const navigate = useNavigate();
  const { status, statusOnline, scanResult, configResult } = useApp();

  return (
    <div className="space-y-8">
      {/* Hero */}
      <div className="card-glass rounded-2xl p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-64 h-64 rounded-full bg-primary/10 blur-3xl pointer-events-none" />
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-primary/10 text-primary text-xs font-medium mb-4">
          <ShieldCheck className="w-3.5 h-3.5" />
          Veilig ontwerp: werkt op een apart profiel, raakt je eigen profiel nooit aan
        </div>
        <h1 className="text-3xl md:text-4xl font-bold tracking-tight mb-3">
          OBS <span className="text-gradient">4K Optimizer</span>
        </h1>
        <p className="text-muted-foreground max-w-2xl text-sm md:text-base leading-relaxed">
          Configureer OBS Studio voor scherpe 4K-opnames met multi-track audio op basis van jouw echte hardware.
          Deze tool maakt een <strong className="text-foreground">apart profiel &quot;4K Optimizer&quot;</strong> en een{' '}
          <strong className="text-foreground">kopie van je actieve scene-collectie</strong> met geoptimaliseerde video-encoder,
          container en audio-sporen. Sluit OBS Studio af voordat je de configuratie toepast.
        </p>
        <div className="flex flex-wrap gap-3 mt-6">
          <Button onClick={() => navigate('/scan')} className="gradient-primary text-primary-foreground font-semibold glow-primary">
            Start met systeemscan <ArrowRight className="w-4 h-4 ml-2" />
          </Button>
          <Button variant="outline" onClick={() => navigate('/audio')}>
            Audio voorkeuren bekijken
          </Button>
        </div>
      </div>

      {/* Live statuskaartjes */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="card-glass rounded-xl p-5">
          <p className="text-xs uppercase tracking-wider text-muted-foreground mb-2">Status OBS Studio</p>
          {!statusOnline ? (
            <p className="text-sm text-muted-foreground">Verbinding met server ophalen...</p>
          ) : status?.obs_running ? (
            <div>
              <p className="text-base font-semibold text-amber-400">OBS draait momenteel</p>
              <p className="text-xs text-muted-foreground mt-1">Sluit OBS volledig af voor Apply of Rollback.</p>
            </div>
          ) : (
            <div>
              <p className="text-base font-semibold text-emerald-400">OBS is gesloten</p>
              <p className="text-xs text-muted-foreground mt-1">Klaar om veilig bestanden te schrijven.</p>
            </div>
          )}
        </div>
        <div className="card-glass rounded-xl p-5">
          <p className="text-xs uppercase tracking-wider text-muted-foreground mb-2">Systeemscan</p>
          {scanResult ? (
            <div>
              <p className="text-base font-semibold text-foreground">Profiel: {scanResult.profile}</p>
              <p className="text-xs text-muted-foreground mt-1 truncate">
                {scanResult.gpus?.[0]?.name ?? 'Geen GPU gedetecteerd'} · {scanResult.ram?.total_gb ?? '?'} GB RAM
              </p>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">Nog geen scan uitgevoerd in deze sessie.</p>
          )}
        </div>
        <div className="card-glass rounded-xl p-5">
          <p className="text-xs uppercase tracking-wider text-muted-foreground mb-2">Laatste toepassing</p>
          {configResult ? (
            configResult.success ? (
              <div>
                <p className="text-base font-semibold text-emerald-400">Toegepast op profiel 4K Optimizer</p>
                <p className="text-xs text-muted-foreground mt-1">Back-upmap is aangemaakt; je kunt altijd terug.</p>
              </div>
            ) : (
              <div>
                <p className="text-base font-semibold text-rose-400">Niet toegepast</p>
                <p className="text-xs text-muted-foreground mt-1 line-clamp-2">{configResult.errors?.[0] ?? 'Zie Configuratie'}</p>
              </div>
            )
          ) : (
            <p className="text-sm text-muted-foreground">Nog geen configuratie toegepast.</p>
          )}
        </div>
      </div>

      {/* 4 stappen */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { step: '1', title: 'Systeemscan', desc: 'Detecteert echte CPU, GPU, RAM en OBS-installatie.', icon: Activity, path: '/scan' },
          { step: '2', title: 'Optimalisatie', desc: 'Berekent passende encoder (NVENC, AMF, QSV of x264) en preset.', icon: Zap, path: '/optimize' },
          { step: '3', title: 'Configureren', desc: 'Schrijft 4K Optimizer profiel + scene-kopie met back-up.', icon: Settings, path: '/configure' },
          { step: '4', title: 'Audio Setup', desc: 'Kies microfoon, systeemgeluid en mix-spoor routing.', icon: Headphones, path: '/audio' },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.step}
              onClick={() => navigate(item.path)}
              className="card-glass rounded-xl p-5 text-left hover:border-primary/40 transition-colors group"
            >
              <div className="flex items-center justify-between mb-4">
                <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center text-primary">
                  <Icon className="w-5 h-5" />
                </div>
                <span className="text-xs text-muted-foreground font-mono">Stap {item.step}</span>
              </div>
              <h3 className="font-semibold mb-1 group-hover:text-primary transition-colors">{item.title}</h3>
              <p className="text-xs text-muted-foreground leading-relaxed">{item.desc}</p>
            </button>
          );
        })}
      </div>

      {/* Profieloverzicht */}
      <div className="card-glass rounded-2xl p-6">
        <h2 className="text-lg font-semibold mb-2">Hardware-profielen die de tool gebruikt</h2>
        <p className="text-xs text-muted-foreground mb-4">
          Op basis van je scan wordt automatisch een niveau gekozen (in Optimalisatie handmatig te wijzigen).
          NVENC AV1 wordt uitsluitend aangeboden als er een RTX 40- of RTX 50-serie GPU is gedetecteerd — niet op RTX 20 of 30.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs md:text-sm border-collapse">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="py-2.5 pr-4 font-medium">Niveau</th>
                <th className="py-2.5 pr-4 font-medium">Doeluitvoer</th>
                <th className="py-2.5 pr-4 font-medium">Encoder-type</th>
                <th className="py-2.5 pr-4 font-medium">Geschatte omvang</th>
                <th className="py-2.5 font-medium">Geschikt voor</th>
              </tr>
            </thead>
            <tbody>
              {profiles.map((p) => (
                <tr key={p.name} className="border-b border-border/40 last:border-b-0">
                  <td className="py-3 pr-4 font-medium text-primary">{p.label}</td>
                  <td className="py-3 pr-4 whitespace-nowrap">{p.target}</td>
                  <td className="py-3 pr-4">{p.codec}</td>
                  <td className="py-3 pr-4 text-muted-foreground whitespace-nowrap">{p.size}</td>
                  <td className="py-3 text-muted-foreground">{p.forWhom}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Eerlijke notities */}
      <div className="rounded-xl border border-border/60 bg-muted/20 p-5 text-xs text-muted-foreground space-y-2 leading-relaxed">
        <p className="font-medium text-foreground text-sm">Hoe dit werkt in OBS (geen mythes):</p>
        <p>• Video-encoder en kwaliteit worden weggeschreven naar <code className="text-foreground">recordEncoder.json</code> in de map van profiel 4K Optimizer.</p>
        <p>• Resolutie, FPS, schaalfilter, <code className="text-foreground">RecFormat2</code>, <code className="text-foreground">RecEncoder</code> en <code className="text-foreground">RecTracks</code> staan in <code className="text-foreground">basic.ini</code> (een bestand <code>record.ini</code> bestaat in OBS niet).</p>
        <p>• Audio-sporen (Mic op spoor 1, systeemgeluid op spoor 2, optioneel beide samen op spoor 3) worden ingesteld via de <code className="text-foreground">mixers</code>-bits van audio-bronnen in de scene-collectiekopie.</p>
      </div>
    </div>
  );
}
