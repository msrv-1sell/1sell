import { Component, useEffect, useState, type ReactNode } from 'react';
import { useRouter } from 'next/router';
import { BaseStoreAppearance, usePublishedAppearance } from './StoreAppearance';

type Renderer = typeof import('./PrivateStudio').default;
type Props = { children: ReactNode };

function BaseShop({ children }: Props) {
  return <BaseStoreAppearance>{children}</BaseStoreAppearance>;
}

function EligibleStudio({ children }: Props) {
  const [Renderer, setRenderer] = useState<Renderer | null>(null);
  useEffect(() => {
    let mounted = true;
    import('./PrivateStudio').then(
      module => { if (mounted) setRenderer(() => module.default); },
      () => { /* Keep the base shop view when the deferred chunk is unavailable. */ },
    );
    return () => { mounted = false; };
  }, []);
  return Renderer ? <Renderer>{children}</Renderer> : <BaseShop>{children}</BaseShop>;
}

class StudioBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    const { children } = this.props;
    return this.state.failed ? <BaseShop>{children}</BaseShop> : <EligibleStudio>{children}</EligibleStudio>;
  }
}

export default function StudioGate({ children, releaseVersion }: Props & { releaseVersion: string }) {
  const { pathname, query } = useRouter();
  const { layout, settings, studio_design, version } = usePublishedAppearance();
  const product = typeof query.id === 'string' ? query.id : undefined;
  const supported = pathname === '/' || pathname === '/catalog' || (pathname === '/product/[id]' && !!product);
  if (settings?.storefront_id !== 'studio-pro') return <>{children}</>;
  if (!supported || layout !== 'editorial' || settings.storefront_version !== releaseVersion || !studio_design) {
    return <BaseShop>{children}</BaseShop>;
  }
  return <StudioBoundary key={JSON.stringify([version, pathname, product])}>{children}</StudioBoundary>;
}
