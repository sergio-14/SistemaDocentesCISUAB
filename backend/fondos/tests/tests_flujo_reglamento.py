"""Flujo del fondo según el reglamento (RR 14-A/2017):

- Art. 18: aprobado, el fondo se ejecuta en su gestión: aprobar lo deja en ejecución.
- Archivar también en ejecución (el docente deja la carrera a mitad de la gestión).
- Art. 28: el informe se presenta a la finalización de la gestión; después queda
  registrado "fuera de plazo" (sin bloquear).
- Art. 8: sin Director activo en la carrera, el fondo presentado espera su revisión.
"""
from datetime import date
from unittest import mock

from rest_framework import status

from fondos.models import AsignacionCarrera, CalendarioAcademico, CargaHoraria, FondoTiempo, Materia, PerfilUsuario
from .tests_usuarios_auditoria import UsuariosBaseTestCase
from .utilidades import forzar_campos

INFORME = {'seccion_academica': '<p>Dicté mis materias.</p>', 'conclusiones_generales': '<p>Cumplí.</p>'}


class BaseFlujo(UsuariosBaseTestCase):
    """Director, Jefe y docente dueño de un fondo 2026 con dos calendarios."""

    def setUp(self):
        super().setUp()
        self.director = self.crear_usuario('director_flujo', 'director', carrera=self.carrera)
        self.jefe = self.crear_usuario('jefe_flujo', 'jefe_estudios', carrera=self.carrera)
        self.dueno = self.crear_usuario('docente_flujo', 'docente', carrera=self.carrera)
        docente = self.crear_docente('FLUJO', usuario=self.dueno)
        PerfilUsuario.objects.filter(user=self.dueno).update(docente=docente)
        AsignacionCarrera.objects.filter(user=self.dueno).update(docente=docente)
        for periodo, inicio, fin in (('1', date(2026, 2, 1), date(2026, 6, 30)), ('2', date(2026, 8, 1), date(2026, 12, 15))):
            CalendarioAcademico.objects.create(
                carrera=self.carrera, gestion=2026, periodo=periodo, dias_feriados_gestion=3,
                fecha_inicio=inicio, fecha_fin=fin,
                fecha_inicio_presentacion_proyectos=inicio, fecha_limite_presentacion_proyectos=fin,
            )
        self.fondo = FondoTiempo.objects.create(docente=docente, carrera=self.carrera, gestion=2026)

    def _estado(self, estado):
        forzar_campos(FondoTiempo.objects.filter(pk=self.fondo.pk), estado=estado)

    def _presentar_informe(self, hoy):
        self._estado('en_ejecucion')
        self.client.force_authenticate(self.dueno)
        with mock.patch('django.utils.timezone.localdate', return_value=hoy):
            response = self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/presentar/', INFORME, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.fondo.refresh_from_db()


class FlujoDelReglamentoTests(BaseFlujo):
    # --- Art. 18: aprobar deja el fondo en ejecución -------------------------------------

    def test_aprobar_deja_el_fondo_en_ejecucion_con_la_aprobacion_en_el_historial(self):
        self._estado('presentado_director')
        self.client.force_authenticate(self.director)

        response = self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/aprobar/', {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'en_ejecucion')
        self.assertEqual(self.fondo.aprobado_por, self.director)
        self.assertIsNotNone(self.fondo.fecha_aprobacion)
        self.assertIsNotNone(self.fondo.fecha_inicio_ejecucion)
        registro = self.fondo.historial.get(tipo_cambio='aprobacion')
        self.assertEqual((registro.estado_anterior, registro.estado_nuevo), ('presentado_director', 'en_ejecucion'))

    # --- Archivar en ejecución -----------------------------------------------------------

    def test_se_archiva_en_ejecucion_pero_no_con_el_informe_presentado(self):
        self.client.force_authenticate(self.director)
        self._estado('informe_presentado')
        no = self.client.delete(f'/api/fondos-tiempo/{self.fondo.pk}/')
        self.assertEqual(no.status_code, status.HTTP_400_BAD_REQUEST, no.data)

        self._estado('en_ejecucion')
        si = self.client.delete(f'/api/fondos-tiempo/{self.fondo.pk}/')
        self.assertEqual(si.status_code, status.HTTP_200_OK, si.data)
        self.fondo.refresh_from_db()
        self.assertTrue(self.fondo.archivado)

    # --- Finalizar sin informe guardado (solo con datos alterados) ------------------------

    def test_finalizar_sin_informe_guardado_avisa_y_no_finaliza(self):
        self._estado('informe_evaluado')
        self.client.force_authenticate(self.director)

        response = self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/finalizar/', {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn('no tiene un informe evaluado', response.data['error'])
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'informe_evaluado')

    # --- Art. 28: el informe no tiene fecha límite -----------------------------------------

    def test_el_informe_no_tiene_fecha_limite_ni_queda_fuera_de_plazo(self):
        # El reglamento no fija una fecha: los informes reales llegaron hasta el 8 de enero.
        self._presentar_informe(date(2027, 1, 8))

        self.assertEqual(self.fondo.estado, 'informe_presentado')
        self.assertEqual(self.fondo.fuera_de_plazo, [])
        self.assertNotIn('plazo', self.fondo.historial.get(tipo_cambio='informe_presentado').descripcion)

    def test_el_fin_del_periodo_es_el_del_ultimo_calendario(self):
        calendario, fin = self.fondo.fin_del_periodo_academico()
        self.assertEqual(fin, date(2026, 12, 15))
        self.assertEqual(calendario.periodo, '2')

    # --- Art. 8: carrera sin Director ----------------------------------------------------

    def test_el_fondo_presentado_sin_director_en_la_carrera_queda_marcado(self):
        self._estado('presentado_director')
        self.client.force_authenticate(self.jefe)

        def sin_director():
            response = self.client.get('/api/fondos-tiempo/')
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            filas = response.data['results'] if isinstance(response.data, dict) else response.data
            return next(f for f in filas if f['id'] == self.fondo.pk)['sin_director']

        self.assertFalse(sin_director())
        AsignacionCarrera.objects.filter(user=self.director, rol='director').update(activo=False)
        self.assertTrue(sin_director())


class QuienElaboraElFondoTests(BaseFlujo):
    """Fondos e informes reales de 2024 y plantilla general de 2023: el docente elabora,
    firma y presenta su fondo; el Jefe de Estudios asigna las materias (Arts. 9, 14 y 18)."""

    ITEM = {'categoria': 'investigacion', 'tipo_actividad': 'participacion_iic_cis',
            'titulo_actividad': 'Participación en el instituto', 'horas': 10, 'gestion': 2026}

    def _item(self, usuario):
        self.client.force_authenticate(usuario)
        return self.client.post('/api/cargas-horarias/', {**self.ITEM, 'docente': self.fondo.docente_id}, format='json')

    def test_el_docente_registra_los_items_de_su_fondo_y_el_jefe_no(self):
        jefe = self._item(self.jefe)
        self.assertEqual(jefe.status_code, status.HTTP_403_FORBIDDEN, jefe.data)

        docente = self._item(self.dueno)
        self.assertEqual(docente.status_code, status.HTTP_201_CREATED, docente.data)
        self.assertTrue(self.fondo.cargas.filter(tipo_actividad='participacion_iic_cis').exists())

    def test_el_docente_presenta_su_fondo_y_el_jefe_no(self):
        url = f'/api/fondos-tiempo/{self.fondo.pk}/presentar-a-director/'
        self.client.force_authenticate(self.jefe)
        self.assertEqual(self.client.patch(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.dueno)
        response = self.client.patch(url)
        # Pasa el permiso: falla solo por los requisitos del fondo (unidades vacías).
        self.assertNotEqual(response.status_code, status.HTTP_403_FORBIDDEN, response.data)
        self.assertIn('La suma de las unidades', str(response.data))

    def test_el_docente_devuelve_a_borrador_su_fondo_rechazado(self):
        self._estado('rechazado')
        url = f'/api/fondos-tiempo/{self.fondo.pk}/volver-a-borrador/'
        self.client.force_authenticate(self.jefe)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.dueno)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_200_OK)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'borrador')

    def test_el_detalle_dice_quien_elabora_y_quien_asigna_materias(self):
        for usuario, editar, materias in ((self.dueno, True, False), (self.jefe, False, True), (self.director, False, False)):
            with self.subTest(usuario=usuario.username):
                self.client.force_authenticate(usuario)
                response = self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/')
                if usuario is self.director:
                    # El Director no ve los borradores ajenos.
                    self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
                    continue
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.data['puede_editar'], editar)
                self.assertEqual(response.data['puede_asignar_materias'], materias)

    def test_la_sub_actividad_academica_es_de_una_materia_asignada_por_el_jefe(self):
        calendario = CalendarioAcademico.objects.get(carrera=self.carrera, gestion=2026, periodo='1')
        materia = Materia.objects.create(nombre='Álgebra', sigla='ALG-FLUJO', carrera=self.carrera, semestre=1, horas_teoricas=2)
        datos = {
            'docente': self.fondo.docente_id, 'categoria': 'academica', 'tipo_actividad': 'elaboracion_examenes',
            'titulo_actividad': 'Elaboración de Exámenes', 'horas': 10, 'materia': materia.pk, 'calendario': calendario.pk,
        }
        self.client.force_authenticate(self.dueno)

        sin_asignar = self.client.post('/api/cargas-horarias/', datos, format='json')
        self.assertEqual(sin_asignar.status_code, status.HTTP_400_BAD_REQUEST, sin_asignar.data)
        self.assertIn('materia', sin_asignar.data)

        # El Jefe le asignó la materia (clases en aula) en ese calendario.
        CargaHoraria.objects.bulk_create([CargaHoraria(
            docente_id=self.fondo.docente_id, fondo=self.fondo, categoria='academica', tipo_actividad='clases_aula',
            materia=materia, calendario=calendario, horas=80, titulo_actividad='Álgebra', creado_por=self.jefe,
        )])
        asignada = self.client.post('/api/cargas-horarias/', datos, format='json')
        self.assertEqual(asignada.status_code, status.HTTP_201_CREATED, asignada.data)


class FaltantesDeLosFlujosTests(BaseFlujo):
    """El docente se entera de su fondo y de su plazo; el Jefe ve sus pendientes reales."""

    def test_el_docente_recibe_el_aviso_de_su_fondo_creado(self):
        from fondos.avisos import avisos_para_usuario, clave_rol
        from fondos.models import HistorialFondo
        HistorialFondo.objects.create(
            fondo_tiempo=self.fondo, usuario=self.jefe, tipo_cambio='creacion', descripcion='Fondo creado',
        )
        perfil = self.dueno.perfil
        avisos = avisos_para_usuario(self.dueno, perfil, FondoTiempo.objects.filter(pk=self.fondo.pk), 'base')
        self.assertEqual([a['evento'] for a in avisos], ['fondo_creado'])
        self.assertEqual(avisos[0]['accion'], 'Completar')

        # Una vez presentado, el aviso de creación ya no vale.
        HistorialFondo.objects.create(
            fondo_tiempo=self.fondo, usuario=self.dueno, tipo_cambio='presentacion', descripcion='Presentado',
            estado_anterior='borrador', estado_nuevo='presentado_director',
        )
        self.assertEqual(avisos_para_usuario(self.dueno, perfil, FondoTiempo.objects.filter(pk=self.fondo.pk), 'base'), [])

    def test_la_lista_marca_fondos_sin_materias_y_los_calificables_sin_informe(self):
        self.client.force_authenticate(self.jefe)
        fila = self._fila()
        self.assertTrue(fila['sin_materias'])
        self.assertFalse(fila['calificable_sin_informe'])

        self._estado('en_ejecucion')
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 10)):
            fila = self._fila()
        self.assertFalse(fila['sin_materias'])
        self.assertFalse(fila['calificable_sin_informe'])
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 16)):
            self.assertTrue(self._fila()['calificable_sin_informe'])

    def _fila(self):
        response = self.client.get('/api/fondos-tiempo/')
        filas = response.data['results'] if isinstance(response.data, dict) else response.data
        return next(f for f in filas if f['id'] == self.fondo.pk)

    def test_el_jefe_elabora_y_presenta_el_fondo_del_docente_sin_cuenta(self):
        sin_cuenta = self.crear_docente('SINCUENTA')
        fondo = FondoTiempo.objects.create(docente=sin_cuenta, carrera=self.carrera, gestion=2026)
        self.client.force_authenticate(self.jefe)

        item = self.client.post('/api/cargas-horarias/', {
            'docente': sin_cuenta.pk, 'categoria': 'investigacion', 'tipo_actividad': 'participacion_iic_cis',
            'titulo_actividad': 'Instituto', 'horas': 10, 'gestion': 2026,
        }, format='json')
        self.assertEqual(item.status_code, status.HTTP_201_CREATED, item.data)
        presentar = self.client.patch(f'/api/fondos-tiempo/{fondo.pk}/presentar-a-director/')
        self.assertNotEqual(presentar.status_code, status.HTTP_403_FORBIDDEN, presentar.data)
        self.assertTrue(self.client.get(f'/api/fondos-tiempo/{fondo.pk}/').data['jefatura_trabaja_el_fondo'])

    def test_el_director_califica_incumplido_sin_informe_terminado_el_periodo(self):
        self._estado('en_ejecucion')
        url = f'/api/fondos-tiempo/{self.fondo.pk}/calificar-sin-informe/'
        self.client.force_authenticate(self.director)
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 10)):
            self.assertEqual(self.client.post(url).status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(self.dueno)
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 16)):
            self.assertIn(self.client.post(url).status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

        self.client.force_authenticate(self.director)
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 12, 16)):
            response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.fondo.refresh_from_db()
        self.assertEqual(self.fondo.estado, 'informe_evaluado')
        informe = self.fondo.informes.get(tipo='parcial')
        self.assertEqual(informe.cumplimiento, 'incumplido')
        self.assertIn('15/12/2026', informe.evaluacion_director)

    def test_el_superusuario_ve_las_carreras_sin_director(self):
        self.client.force_authenticate(self.superuser)
        nombres = lambda: [c['nombre'] for c in self.client.get('/api/mi-cuenta/').data['superusuario']['carreras_sin_director']]
        self.assertNotIn(self.carrera.nombre, nombres())
        AsignacionCarrera.objects.filter(user=self.director, rol='director').update(activo=False)
        self.assertIn(self.carrera.nombre, nombres())

    def test_el_docente_registra_sub_actividades_de_su_materia_en_otra_carrera(self):
        calendario_civil = CalendarioAcademico.objects.create(
            carrera=self.otra_carrera, gestion=2026, periodo='1', dias_feriados_gestion=3,
            fecha_inicio=date(2026, 2, 1), fecha_fin=date(2026, 6, 30),
            fecha_inicio_presentacion_proyectos=date(2026, 2, 1), fecha_limite_presentacion_proyectos=date(2026, 6, 30),
        )
        materia_civil = Materia.objects.create(nombre='Estática', sigla='EST-CIV', carrera=self.otra_carrera, semestre=2, horas_teoricas=2)
        # El Jefe de Civil le asignó la materia (entra al fondo del docente en Sistemas).
        CargaHoraria.objects.bulk_create([CargaHoraria(
            docente_id=self.fondo.docente_id, fondo=self.fondo, categoria='academica', tipo_actividad='clases_aula',
            materia=materia_civil, calendario=calendario_civil, horas=80, titulo_actividad='Estática', creado_por=self.jefe,
        )])
        self.client.force_authenticate(self.dueno)

        calendarios = self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/').data['calendarios_materias']
        civil = next(c for c in calendarios if c['id'] == calendario_civil.pk)
        self.assertIn('Civil', civil['nombre'])

        response = self.client.post('/api/cargas-horarias/', {
            'docente': self.fondo.docente_id, 'categoria': 'academica', 'tipo_actividad': 'elaboracion_examenes',
            'titulo_actividad': 'Elaboración de Exámenes', 'horas': 10, 'materia': materia_civil.pk, 'calendario': calendario_civil.pk,
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)

        # "Materias asignadas" de la otra carrera: solo la clase, no la sub-actividad del docente.
        self.client.force_authenticate(self.superuser)
        listadas = self.client.get('/api/cargas-horarias/', {'otra_carrera': 1}).data
        listadas = listadas.get('results', listadas) if isinstance(listadas, dict) else listadas
        self.assertEqual([c['tipo_actividad'] for c in listadas if c['materia'] == materia_civil.pk], ['clases_aula'])

    def test_el_informe_es_solo_lo_que_redacta_el_docente_sin_tablas(self):
        # Como el informe de ejemplo de la carrera (2024): carta con lo que el docente redacta por
        # unidad y las conclusiones; ninguna tabla armada con las horas del fondo.
        import io
        from docx import Document
        self._estado('en_ejecucion')
        CargaHoraria.objects.bulk_create([CargaHoraria(
            docente_id=self.fondo.docente_id, fondo=self.fondo, categoria='investigacion',
            tipo_actividad='participacion_iic_cis', titulo_actividad='Instituto', horas=40, creado_por=self.dueno,
        )])
        self._presentar_informe(date(2026, 11, 20))

        word = self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/word-informe/')
        self.assertEqual(word.status_code, status.HTTP_200_OK)
        documento = Document(io.BytesIO(b''.join(word.streaming_content) if word.streaming else word.content))
        textos = [p.text for p in documento.paragraphs]
        self.assertNotIn('PARTE I: PLANIFICACIÓN', textos)
        self.assertNotIn('PARTE II: EJECUCIÓN', textos)
        celdas = [celda.text for tabla in documento.tables for fila in tabla.rows for celda in fila.cells]
        self.assertNotIn('Investigación', celdas)
        self.assertIn('Dicté mis materias.', ' '.join(textos))

        pdf = self.client.get(f'/api/fondos-tiempo/{self.fondo.pk}/pdf-informe/')
        self.assertEqual(pdf.status_code, status.HTTP_200_OK)

    def _lineas_pdf_fondo(self, fondo):
        """Líneas "texto ..... N Hrs/Sem" de la cabecera del PDF del fondo (texto, valor)."""
        from fondos.utils import pdf_generator
        with mock.patch.object(pdf_generator, '_linea_con_leader', wraps=pdf_generator._linea_con_leader) as linea:
            pdf_generator.FondoPDFGenerator.generar_reporte_individual(fondo)
        return [(llamada.args[0], llamada.args[1]) for llamada in linea.call_args_list]

    def test_la_materia_de_otro_paralelo_no_se_repite_por_sus_sub_actividades(self):
        calendario = CalendarioAcademico.objects.get(carrera=self.carrera, gestion=2026, periodo='2')
        materia = Materia.objects.create(nombre='Programación I', sigla='PRO-PAR', carrera=self.carrera, semestre=1,
                                         horas_teoricas=4, horas_practicas=4)
        comunes = dict(docente_id=self.fondo.docente_id, fondo=self.fondo, categoria='academica', materia=materia,
                       calendario=calendario, creado_por=self.dueno)
        CargaHoraria.objects.bulk_create([
            CargaHoraria(tipo_actividad='clases_aula', paralelo='B', horas=160, **comunes),
            CargaHoraria(tipo_actividad='preparacion_temas', titulo_actividad='Preparación de temas', horas=40, **comunes),
        ])

        nombres = [texto for texto, valor in self._lineas_pdf_fondo(self.fondo) if texto.startswith('Programación I')]
        self.assertEqual(nombres, ['Programación I - B'])

    def test_el_docente_con_cargo_figura_con_su_cargo_a_tiempo_completo(self):
        import io
        from docx import Document
        AsignacionCarrera.objects.create(user=self.jefe, carrera=self.carrera, rol='docente')
        docente_jefe = self.crear_docente('JEFEDOC', usuario=self.jefe, dedicacion='horario_40')
        AsignacionCarrera.objects.filter(user=self.jefe, rol='docente').update(docente=docente_jefe)
        PerfilUsuario.objects.filter(user=self.jefe).update(docente=docente_jefe)
        fondo = FondoTiempo.objects.create(docente=docente_jefe, carrera=self.carrera, gestion=2026)
        forzar_campos(FondoTiempo.objects.filter(pk=fondo.pk), estado='en_ejecucion')

        # Informe de gestión: la misma dedicación (lo usa la tabla de cumplimiento por docente).
        from fondos.utils.informe_texto import dedicacion_con_cargo
        self.assertEqual(dedicacion_con_cargo(fondo), 'Jefe(a) de Estudios (T.C.) + docencia Horario 40 hrs/mes')
        self.assertEqual(dedicacion_con_cargo(self.fondo), 'Horario 40 hrs/mes')
        # Cabecera del fondo: el cargo es su tiempo completo (las 40 h/sem del cálculo).
        self.assertIn(('Jefe(a) de Estudios (T.C.) + docencia Horario 40 hrs/mes', '40 Hrs/Sem'), self._lineas_pdf_fondo(fondo))
        # Informe: "en mi calidad de Jefe(a) de Estudios a Tiempo Completo (T.C.) y docente ...".
        self.client.force_authenticate(self.superuser)
        word = self.client.get(f'/api/fondos-tiempo/{fondo.pk}/word-informe/')
        self.assertEqual(word.status_code, status.HTTP_200_OK)
        texto = ' '.join(p.text for p in Document(io.BytesIO(b''.join(word.streaming_content) if word.streaming else word.content)).paragraphs)
        self.assertIn('en mi calidad de Jefe(a) de Estudios a Tiempo Completo (T.C.) y docente con dedicación a Horario 40 hrs/mes', texto)

    def test_el_jefe_registra_el_informe_del_docente_sin_cuenta(self):
        sin_cuenta = self.crear_docente('SININFORME')
        fondo = FondoTiempo.objects.create(docente=sin_cuenta, carrera=self.carrera, gestion=2026)
        forzar_campos(FondoTiempo.objects.filter(pk=fondo.pk), estado='en_ejecucion')
        self.client.force_authenticate(self.jefe)

        self.assertTrue(self.client.get(f'/api/fondos-tiempo/{fondo.pk}/').data['puede_editar_informe'])
        response = self.client.post(f'/api/fondos-tiempo/{fondo.pk}/presentar/', INFORME, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        fondo.refresh_from_db()
        self.assertEqual(fondo.estado, 'informe_presentado')
        self.assertIn('Jefatura de Estudios registró', fondo.historial.get(tipo_cambio='informe_presentado').descripcion)

        # Con cuenta, el Jefe no redacta el informe del docente.
        self._estado('en_ejecucion')
        self.assertEqual(
            self.client.post(f'/api/fondos-tiempo/{self.fondo.pk}/presentar/', INFORME, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
