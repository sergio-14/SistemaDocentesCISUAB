import { useState } from 'react';
import toast from 'react-hot-toast';
import api from '../../apis/api';
import ModalConfirmar from '../common/ModalConfirmar';
import { getApiErrorMessage } from '../../utils/formErrors';

const FECHAS = [
  ['fecha_presentacion', 'Presentación del fondo'],
  ['fecha_aprobacion', 'Aprobación'],
  ['fecha_informe', 'Presentación del informe'],
  ['fecha_finalizacion', 'Finalización'],
];

const CUMPLIMIENTOS = [
  ['cumplido', 'Cumplido'],
  ['parcial', 'Cumplimiento parcial'],
  ['incumplido', 'Incumplido'],
];

const CAMPO = 'mt-1 block w-full rounded-xl border-0 bg-white px-3 py-2 text-sm text-slate-800 ring-1 ring-inset ring-azulado-300 focus:outline-none focus:ring-2 focus:ring-blue-900/40';
const ARCHIVO = 'mt-1 block w-full text-xs text-slate-600 file:mr-3 file:rounded-full file:border-0 file:bg-azulado-100 file:px-3 file:py-1.5 file:font-semibold file:text-blue-900 hover:file:bg-azulado-200';

/**
 * Registro histórico: el fondo de una gestión que ya terminó se registra finalizado con sus
 * fechas reales, la evaluación del informe y los PDF firmados del fondo y del informe.
 */
function ModalRegistroHistorico({ fondo, onRegistrado, onCancelar }) {
  const [datos, setDatos] = useState({ cumplimiento: 'cumplido', evaluacion_director: '' });
  const [archivos, setArchivos] = useState({ pdf_fondo_firmado: null, pdf_informe_firmado: null });
  const hoy = new Date().toLocaleDateString('en-CA');
  const cambiar = (campo) => (e) => setDatos((d) => ({ ...d, [campo]: e.target.value }));
  const elegir = (campo) => (e) => setArchivos((a) => ({ ...a, [campo]: e.target.files?.[0] || null }));

  const registrar = async () => {
    const falta = FECHAS.find(([campo]) => !datos[campo]);
    if (falta) throw new Error(`Indique la fecha de ${falta[1].toLowerCase()}.`);
    if (!archivos.pdf_fondo_firmado) throw new Error('Adjunte el PDF firmado del fondo.');
    if (!archivos.pdf_informe_firmado) throw new Error('Adjunte el PDF firmado del informe.');
    const payload = new FormData();
    Object.entries(datos).forEach(([campo, valor]) => payload.append(campo, valor));
    Object.entries(archivos).forEach(([campo, archivo]) => payload.append(campo, archivo));
    try {
      await api.post(`/fondos-tiempo/${fondo.id}/registrar-historico/`, payload, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
    } catch (err) {
      throw new Error(getApiErrorMessage(err, 'No se pudo registrar el fondo.'));
    }
    toast.success('Fondo registrado como finalizado.');
    await onRegistrado?.();
  };

  return (
    <ModalConfirmar
      etiqueta="Fondo de tiempo"
      titulo="Registrar fondo finalizado"
      mensaje={<>Fondo {fondo.gestion} de <strong className="text-blue-900">{fondo.docente?.nombre_completo || 'el docente'}</strong>, con sus fechas reales y los PDF firmados.</>}
      textoAccion="Registrar"
      textoTrabajando="Registrando..."
      onConfirmar={registrar}
      onCancelar={onCancelar}
    >
      <div className="space-y-4 text-sm">
        <div className="grid gap-3 sm:grid-cols-2">
          {FECHAS.map(([campo, nombre]) => (
            <label key={campo} className="block font-medium text-slate-700">
              {nombre}
              <input type="date" max={hoy} value={datos[campo] || ''} onChange={cambiar(campo)} className={CAMPO} />
            </label>
          ))}
        </div>
        <label className="block font-medium text-slate-700">
          Evaluación del informe
          <select value={datos.cumplimiento} onChange={cambiar('cumplimiento')} className={CAMPO}>
            {CUMPLIMIENTOS.map(([valor, nombre]) => <option key={valor} value={valor}>{nombre}</option>)}
          </select>
        </label>
        <label className="block font-medium text-slate-700">
          Observación del Director <span className="font-normal text-slate-500">(opcional)</span>
          <textarea rows={2} value={datos.evaluacion_director} onChange={cambiar('evaluacion_director')} className={CAMPO} />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block font-medium text-slate-700">
            PDF firmado del fondo
            <input type="file" accept="application/pdf,.pdf" onChange={elegir('pdf_fondo_firmado')} className={ARCHIVO} />
          </label>
          <label className="block font-medium text-slate-700">
            PDF firmado del informe
            <input type="file" accept="application/pdf,.pdf" onChange={elegir('pdf_informe_firmado')} className={ARCHIVO} />
          </label>
        </div>
      </div>
    </ModalConfirmar>
  );
}

export default ModalRegistroHistorico;
