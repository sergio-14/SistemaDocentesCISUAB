"""Registro histórico: el fondo de una gestión ya terminada se registra finalizado con sus
fechas reales, la evaluación del informe y los PDF firmados del fondo y del informe.

- Solo con la gestión terminada (su último calendario ya pasó) y el fondo completo en borrador.
- Lo registra el superusuario o el Director de la carrera; nadie su propio fondo; el fondo
  del Director, solo el superusuario.
- Arts. 15 y 18: "fuera de plazo" se mide con la fecha real de presentación.
- No genera avisos: el historial queda con la fecha real de finalización.
"""
from datetime import date
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status

from fondos.models import AsignacionCarrera, FondoTiempo, InformeFondo
from fondos.views import FondoTiempoViewSet
from .tests_flujo_reglamento import BaseFlujo
from .utilidades import forzar_campos

HOY = date(2027, 1, 20)  # la gestión 2026 ya terminó (último calendario: 15/12/2026)


def pdf(nombre):
    return SimpleUploadedFile(nombre, b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF', content_type='application/pdf')


class RegistroHistoricoTests(BaseFlujo):

    def _datos(self, **cambios):
        datos = {
            'fecha_presentacion': '2026-03-10', 'fecha_aprobacion': '2026-03-20',
            'fecha_informe': '2026-12-20', 'fecha_finalizacion': '2027-01-08',
            'cumplimiento': 'cumplido', 'evaluacion_director': 'Cumplió lo planificado.',
            'seccion_academica': '<p>Dicté mis materias.</p>',
            'pdf_fondo_firmado': pdf('fondo.pdf'), 'pdf_informe_firmado': pdf('informe.pdf'),
        }
        datos.update(cambios)
        return {k: v for k, v in datos.items() if v is not None}

    def _registrar(self, usuario, hoy=HOY, completo=True, **cambios):
        self.client.force_authenticate(usuario)
        with mock.patch('django.utils.timezone.localdate', return_value=hoy), \
                mock.patch.object(FondoTiempoViewSet, '_error_para_presentar',
                                  return_value='' if completo else 'Falta el programa analítico de Cálculo I.'):
            return self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/registrar-historico/',
                                    self._datos(**cambios), format='multipart')

    def _puede(self, usuario, hoy=HOY):
        self.client.force_authenticate(usuario)
        with mock.patch('django.utils.timezone.localdate', return_value=hoy):
            return self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/').data['puede_registrar_historico']

    # --- El registro completo --------------------------------------------------------

    def test_el_director_registra_el_fondo_finalizado_con_sus_fechas_reales(self):
        response = self._registrar(self.director)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'finalizado')
        self.assertTrue(self.fondo.registro_historico)
        self.assertEqual(self.fondo.fecha_presentacion.date(), date(2026, 3, 10))
        self.assertEqual(self.fondo.fecha_aprobacion.date(), date(2026, 3, 20))
        self.assertEqual(self.fondo.fecha_inicio_ejecucion.date(), date(2026, 3, 20))
        self.assertEqual(self.fondo.fecha_informe.date(), date(2026, 12, 20))
        self.assertEqual(self.fondo.fecha_finalizacion.date(), date(2027, 1, 8))
        self.assertEqual(self.fondo.aprobado_por, self.director)
        self.assertTrue(self.fondo.pdf_fondo_firmado.name.endswith('.pdf'))
        self.assertTrue(self.fondo.pdf_informe_firmado.name.endswith('.pdf'))
        self.assertEqual(self.fondo.fuera_de_plazo, [])

        informe = self.fondo.informes.get()
        self.assertEqual((informe.estado, informe.cumplimiento), ('aprobado', 'cumplido'))
        self.assertEqual(informe.evaluado_por, self.director)
        self.assertEqual(informe.elaborado_por, self.dueno)
        self.assertEqual(informe.fecha_evaluacion, date(2027, 1, 8))
        self.assertEqual(informe.evaluacion_director, 'Cumplió lo planificado.')
        self.assertIn('Dicté mis materias', informe.seccion_academica)

        registro = self.fondo.historial.get()
        self.assertEqual((registro.estado_anterior, registro.estado_nuevo), ('borrador', 'finalizado'))
        self.assertEqual(registro.fecha.date(), date(2027, 1, 8))
        self.assertIn('Registro histórico', registro.descripcion)
        self.assertIn('10/03/2026', registro.descripcion)

    def test_el_superusuario_tambien_lo_registra(self):
        response = self._registrar(self.superuser)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_presentado_despues_del_plazo_queda_fuera_de_plazo_con_la_fecha_real(self):
        # Primer semestre: plazo hasta el 30/06/2026. Presentado el 05/07/2026.
        vencido = [{'plazo': 'programas analíticos', 'calendario': 'Primer Semestre 2026',
                    'fecha_limite': '2026-06-30', 'fecha_presentacion': '2026-07-05'}]
        with mock.patch.object(FondoTiempo, 'plazos_vencidos', autospec=True, return_value=vencido) as plazos:
            response = self._registrar(self.director, fecha_presentacion='2026-07-05', fecha_aprobacion='2026-07-10')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(plazos.call_args.args[1], date(2026, 7, 5))  # la fecha real, no la de hoy
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.fuera_de_plazo, vencido)
        self.assertIn('límite 30/06/2026, presentado 05/07/2026', self.fondo.historial.get().descripcion)

    def test_no_genera_avisos(self):
        self._registrar(self.director)
        for usuario in (self.dueno, self.jefe, self.director):
            self.client.force_authenticate(usuario)
            avisos = self.client.get('/api/fondos-tiempo/novedades/').data['avisos']
            self.assertEqual([a for a in avisos if a.get('fondo_id') == self.fondo.pk], [], usuario.username)

    def test_no_genera_avisos_en_tiempo_real(self):
        # Quien está conectado tampoco recibe el aviso; solo se actualiza la vista del fondo.
        with mock.patch('fondos.tiempo_real.publicar') as publicar, \
                self.captureOnCommitCallbacks(execute=True):
            response = self._registrar(self.director)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        enviados = [mensaje for llamada in publicar.call_args_list for _, mensaje in llamada.args[0]]
        self.assertTrue(enviados)
        self.assertEqual([m for m in enviados if m.get('type') == 'aviso.nuevo'], [])

    # --- Cuándo se puede ---------------------------------------------------------------

    def test_no_con_la_gestion_en_curso(self):
        en_curso = dict(hoy=date(2026, 12, 10), fecha_informe='2026-12-01', fecha_finalizacion='2026-12-05')
        response = self._registrar(self.superuser, **en_curso)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('todavía no terminó', response.data['error'])
        self.assertFalse(self._puede(self.superuser, hoy=date(2026, 12, 10)))
        # El Director no ve el borrador de la gestión en curso hasta que se presenta.
        self.assertEqual(self._registrar(self.director, **en_curso).status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(self._puede(self.director))

    def test_no_si_el_fondo_no_esta_en_borrador(self):
        self._estado('en_ejecucion')
        response = self._registrar(self.director)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(self._puede(self.director))

    def test_no_si_el_fondo_esta_archivado(self):
        # Ni el superusuario: un fondo archivado no está entre los que se registran (404);
        # primero se restaura.
        forzar_campos(FondoTiempo.objects.filter(pk=self.fondo.pk), archivado=True)
        response = self._registrar(self.superuser)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'borrador')

    def test_no_si_el_fondo_esta_incompleto(self):
        response = self._registrar(self.director, completo=False)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('programa analítico', response.data['error'])
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'borrador')

    # --- Quién -------------------------------------------------------------------------

    def test_ni_el_docente_ni_jefatura(self):
        for usuario in (self.dueno, self.jefe):
            self.assertEqual(self._registrar(usuario).status_code, status.HTTP_403_FORBIDDEN, usuario.username)
            self.assertFalse(self._puede(usuario), usuario.username)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'borrador')

    def test_el_director_no_ve_ni_restaura_el_borrador_archivado(self):
        # Ve el borrador de la gestión terminada para registrarlo, pero no si está archivado:
        # ese lo restaura la Jefatura de Estudios.
        forzar_campos(FondoTiempo.objects.filter(pk=self.fondo.pk), archivado=True)
        self.client.force_authenticate(self.director)
        with mock.patch('django.utils.timezone.localdate', return_value=HOY):
            detalle = self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/')
            restaurar = self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/restaurar/')
        self.assertEqual(detalle.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(restaurar.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(FondoTiempo.objects.get(pk=self.fondo.pk).archivado)

    def test_el_fondo_del_director_lo_registra_solo_el_superusuario(self):
        docente_director = self.crear_docente('DIRECTOR', usuario=self.director)
        AsignacionCarrera.objects.filter(user=self.director).update(docente=docente_director)
        self.fondo = FondoTiempo.objects.create(docente=docente_director, carrera=self.carrera, gestion=2026)

        self.assertEqual(self._registrar(self.director).status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(self._puede(self.director))
        self.assertTrue(self._puede(self.superuser))
        self.assertEqual(self._registrar(self.superuser).status_code, status.HTTP_200_OK)

    # --- Los datos ---------------------------------------------------------------------

    def test_fechas_obligatorias_y_en_orden(self):
        falta = self._registrar(self.director, fecha_aprobacion=None)
        self.assertEqual(falta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('fecha_aprobacion', falta.data)

        desorden = self._registrar(self.director, fecha_informe='2026-03-01')
        self.assertEqual(desorden.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('fecha_informe', desorden.data)

        futura = self._registrar(self.director, fecha_finalizacion='2027-02-01')
        self.assertEqual(futura.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('fecha_finalizacion', futura.data)

        otra_gestion = self._registrar(self.director, fecha_presentacion='2023-03-10')
        self.assertEqual(otra_gestion.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('fecha_presentacion', otra_gestion.data)

    def test_evaluacion_y_pdf_firmados_obligatorios(self):
        response = self._registrar(self.director, cumplimiento='excelente', pdf_informe_firmado=None,
                                   pdf_fondo_firmado=SimpleUploadedFile('fondo.pdf', b'no es pdf'))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual({'cumplimiento', 'pdf_fondo_firmado', 'pdf_informe_firmado'} - set(response.data), set())
        self.assertFalse(InformeFondo.objects.filter(fondo_tiempo=self.fondo).exists())
