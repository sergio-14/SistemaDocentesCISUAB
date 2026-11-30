import { useEffect, useState } from 'react';
import { Outlet, Link, useLocation } from 'react-router-dom';
import { LayoutGrid, School, Users } from 'lucide-react';
import ThemeToggle from '../ThemeToggle';
import Sidebar from '../Sidebar';
import useSinElevacionPoa from '../../utils/useSinElevacionPoa';
import useModoClaro from '../../utils/useModoClaro';

// Menú de Usuarios y Carreras: el mismo sidebar de Fondo de Tiempo con estos enlaces.
const SECCIONES_ADMINISTRACION = [
    { titulo: 'Principal', items: [{ path: '/', icon: LayoutGrid, label: 'Panel de módulos' }] },
    {
        titulo: 'Administración',
        items: [
            { path: '/usuarios', icon: Users, label: 'Usuarios' },
            { path: '/carreras', icon: School, label: 'Carreras' },
        ],
    },
];

const TITULOS = { '/usuarios': 'Usuarios', '/carreras': 'Carreras' };

// soloClaro: Usuarios y Carreras con el mismo esquema que Fondo de Tiempo (sidebar azul a la
// izquierda, panel azulado redondeado del lado del sidebar y menú deslizable en el celular).
const SimpleLayout = ({
    theme,
    setTheme,
    soloClaro = false,
    user,
    onLogout,
    sidebarCollapsed = false,
    setSidebarCollapsed,
    onProfileUpdate,
}) => {
    useSinElevacionPoa();
    useModoClaro(soloClaro);
    const location = useLocation();

    const [esMovil, setEsMovil] = useState(() => window.matchMedia('(max-width: 1023px)').matches);
    const [menuMovilAbierto, setMenuMovilAbierto] = useState(false);

    useEffect(() => {
        const media = window.matchMedia('(max-width: 1023px)');
        const actualizar = () => setEsMovil(media.matches);
        media.addEventListener('change', actualizar);
        return () => media.removeEventListener('change', actualizar);
    }, []);

    useEffect(() => {
        setMenuMovilAbierto(false);
    }, [location.pathname]);

    // Como en FondoTiempoLayout: los modales (ModalCentrado) se centran a la derecha del sidebar.
    const anchoSidebar = esMovil ? '0rem' : (sidebarCollapsed ? '5rem' : '18rem');
    useEffect(() => {
        if (!soloClaro) return undefined;
        document.documentElement.style.setProperty('--fondo-sidebar-width', anchoSidebar);
        return () => {
            document.documentElement.style.removeProperty('--fondo-sidebar-width');
        };
    }, [soloClaro, anchoSidebar]);

    if (soloClaro) {
        // "Panel de módulos" (/) no se marca como página abierta.
        const secciones = SECCIONES_ADMINISTRACION;
        return (
            <div className="flex h-screen overflow-hidden bg-azulado-100 lg:bg-gradient-to-b lg:from-blue-900 lg:to-blue-950">
                <Sidebar
                    user={user}
                    onLogout={onLogout}
                    collapsed={sidebarCollapsed}
                    setCollapsed={setSidebarCollapsed}
                    esMovil={esMovil}
                    menuMovilAbierto={menuMovilAbierto}
                    onCerrarMenuMovil={() => setMenuMovilAbierto(false)}
                    onProfileUpdate={onProfileUpdate}
                    secciones={secciones}
                />

                {esMovil && menuMovilAbierto && (
                    <button
                        type="button"
                        aria-label="Cerrar menú"
                        onClick={() => setMenuMovilAbierto(false)}
                        className="fixed inset-0 z-30 bg-blue-950/40"
                    />
                )}

                <main
                    className={`flex-1 min-w-0 h-screen flex flex-col transition-all duration-300 ${
                        sidebarCollapsed ? 'lg:ml-20' : 'lg:ml-72'
                    }`}
                >
                    <div className="lg:hidden flex items-center gap-3 px-4 h-14 flex-shrink-0 bg-gradient-to-r from-blue-900 to-blue-950 text-white">
                        <button
                            type="button"
                            onClick={() => setMenuMovilAbierto(true)}
                            aria-label="Abrir menú"
                            className="p-2 -ml-2 rounded-full hover:bg-white/10"
                        >
                            <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
                            </svg>
                        </button>
                        <span className="text-sm font-semibold">{TITULOS[location.pathname.replace(/\/+$/, '')] || 'Administración'}</span>
                    </div>
                    <div className="flex-1 min-h-0 overflow-y-auto bg-azulado-100 lg:rounded-l-[2rem]">
                        <Outlet />
                    </div>
                </main>
            </div>
        );
    }

    return (
        <div className={`relative min-h-screen bg-slate-50 dark:bg-slate-900${theme === 'dark' ? ' dark' : ''}`}>
            {/* Selector de Tema - Flotante Global */}
            <ThemeToggle theme={theme} setTheme={setTheme} />

            <Link
                to="/"
                className="simple-layout-back-button absolute top-3 left-3 md:top-6 md:left-6 z-10 flex items-center gap-1.5 md:gap-2 px-3 py-1.5 md:px-4 md:py-2 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 text-sm md:text-base rounded-full shadow-md hover:shadow-lg transition-all border border-slate-200 dark:border-slate-700"
            >
                <svg className="w-4 h-4 md:w-5 md:h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" /></svg>
                <span>Volver al Panel</span>
            </Link>
            {/* El contenido se renderizará aquí */}
            <Outlet />
        </div>
    );
};

export default SimpleLayout;
