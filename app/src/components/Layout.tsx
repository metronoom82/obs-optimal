import type { ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router';
import {
  Activity,
  Settings,
  Headphones,
  Zap,
  Home,
  ChevronRight,
  Monitor,
  GitBranch,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { useApp } from '@/hooks/useApp';

const navItems = [
  { path: '/', icon: Home, label: 'Dashboard' },
  { path: '/scan', icon: Activity, label: 'Systeemscan' },
  { path: '/optimize', icon: Zap, label: 'Optimalisatie' },
  { path: '/configure', icon: Settings, label: 'Configuratie' },
  { path: '/audio', icon: Headphones, label: 'Audio Setup' },
];

const stepOrder = ['/', '/scan', '/optimize', '/configure', '/audio'];

export default function Layout({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const currentPath = location.pathname;
  const { status, statusOnline } = useApp();

  const currentStepIndex = stepOrder.indexOf(currentPath);
  const progress = currentStepIndex >= 0 ? (currentStepIndex / (stepOrder.length - 1)) * 100 : 0;

  const renderBadge = () => {
    if (!statusOnline) {
      return (
        <div
          className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-zinc-500/10 border border-zinc-500/30"
          title="De backend op /api/status is nog niet bereikbaar"
        >
          <div className="w-1.5 h-1.5 rounded-full bg-zinc-400" />
          <span className="text-xs font-medium text-zinc-300">Backend offline / laden...</span>
        </div>
      );
    }
    if (status?.obs_running) {
      return (
        <div
          className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-amber-500/15 border border-amber-500/30"
          title="OBS Studio draait nu. Sluit OBS volledig af voordat je instellingen toepast of back-ups terugzet."
        >
          <div className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
          <span className="text-xs font-medium text-amber-300">OBS draait — sluit OBS voor Apply</span>
        </div>
      );
    }
    return (
      <div
        className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/20"
        title="OBS Studio draait niet; bestanden kunnen veilig worden aangepast."
      >
        <div className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
        <span className="text-xs font-medium text-emerald-400">
          OBS gesloten · Gereed
          {typeof status?.backups_count === 'number' && status.backups_count > 0
            ? ` · ${status.backups_count} back-up(s)`
            : ''}
        </span>
      </div>
    );
  };

  return (
    <div className="flex h-screen w-full bg-background overflow-hidden">
      {/* Sidebar */}
      <aside className="w-60 md:w-64 flex-shrink-0 bg-sidebar-background border-r border-sidebar-border flex flex-col">
        <div className="p-5 md:p-6 border-b border-sidebar-border">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl gradient-primary flex items-center justify-center glow-primary">
              <Monitor className="w-5 h-5 text-primary-foreground" />
            </div>
            <div>
              <h1 className="text-sm font-bold text-sidebar-foreground leading-tight">OBS 4K</h1>
              <p className="text-xs text-muted-foreground">Optimizer</p>
            </div>
          </div>
        </div>

        <nav className="flex-1 p-4 space-y-1">
          {navItems.map((item) => {
            const isActive = currentPath === item.path;
            const isPast = stepOrder.indexOf(item.path) < currentStepIndex;
            const Icon = item.icon;

            return (
              <button
                key={item.path}
                onClick={() => navigate(item.path)}
                className={cn(
                  'w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all duration-200 group text-left',
                  isActive
                    ? 'bg-sidebar-primary/10 text-sidebar-primary shadow-sm'
                    : isPast
                    ? 'text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-foreground'
                    : 'text-sidebar-foreground/60 hover:bg-sidebar-accent/50 hover:text-sidebar-foreground/80',
                )}
              >
                <Icon
                  className={cn(
                    'w-4 h-4 transition-colors',
                    isActive ? 'text-sidebar-primary' : 'text-sidebar-foreground/40 group-hover:text-sidebar-foreground/60',
                  )}
                />
                <span>{item.label}</span>
                {isActive && <ChevronRight className="ml-auto w-3.5 h-3.5 text-sidebar-primary" />}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-sidebar-border">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-muted-foreground">Stap in wizard</span>
            <span className="text-xs font-medium text-primary">{Math.round(progress)}%</span>
          </div>
          <div className="w-full h-1.5 bg-sidebar-accent rounded-full overflow-hidden">
            <div
              className="h-full gradient-primary transition-all duration-500 ease-out"
              style={{ width: `${progress}%` }}
            />
          </div>
          <p className="text-[11px] text-muted-foreground/80 mt-3 leading-relaxed">
            Werkt op een apart profiel <span className="text-sidebar-foreground/80">4K Optimizer</span>. Je eigen profielen blijven ongemoeid.
          </p>
        </div>

        <div className="p-4 border-t border-sidebar-border">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <GitBranch className="w-3 h-3" />
            <span>{status?.version ? `v${status.version}` : 'v1.0.0'}</span>
          </div>
        </div>
      </aside>

      {/* Hoofdcontent */}
      <main className="flex-1 flex flex-col overflow-hidden min-w-0">
        <header className="h-16 border-b border-border flex items-center justify-between px-4 md:px-8 flex-shrink-0 gap-3">
          <div className="flex items-center gap-1.5 text-xs md:text-sm text-muted-foreground overflow-x-auto whitespace-nowrap">
            {navItems.map((item, i) => (
              <span key={item.path} className="flex items-center gap-1.5">
                {i > 0 && <ChevronRight className="w-3.5 h-3.5 flex-shrink-0" />}
                <span className={currentPath === item.path ? 'text-foreground font-medium' : ''}>
                  {item.label}
                </span>
              </span>
            ))}
          </div>
          <div className="flex items-center gap-3 flex-shrink-0">{renderBadge()}</div>
        </header>

        <div className="flex-1 overflow-y-auto p-4 md:p-8">
          <div className="max-w-5xl mx-auto">{children}</div>
        </div>
      </main>
    </div>
  );
}
