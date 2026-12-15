# Requirements Document

## Introduction

Aplicación web local para que Unicef (caso ficticio, NO oficial) registre donaciones en dinero y emita certificados fiscales válidos según el art. 24 de la Ley 49/2002, que permiten al donante aplicar la deducción en el IRPF. Los usuarios son el personal de la ONG (administra) y la persona donante (consulta y descarga su certificado). Todos los datos de demo son sintéticos.

Los requisitos se identifican con IDs trazables: RF-xx (funcionales) y RNF-xx (no funcionales). Se clasifican en **Núcleo** (RF-01 a RF-05), **Mejora** (RF-06 a RF-08) y **Desafío** (RF-09 y RF-10). Cumplen los steering del proyecto: product, tech, structure, code-style, accessibility, responsive y legal-rgpd.

## Glossary

- **Aplicación**: aplicación web Flask que implementa todo lo descrito en este documento.
- **Panel_Admin**: área de la Aplicación reservada al personal de la ONG.
- **Portal_Publico**: área de la Aplicación accesible a cualquier persona sin autenticar.
- **Entidad**: organización donataria (Unicef ficticia) cuya ficha se gestiona en la Aplicación.
- **Donante**: persona física o jurídica que realiza donaciones.
- **Donacion**: donativo en dinero registrado en la Aplicación.
- **Forma_Pago**: uno de los valores transferencia, tarjeta, domiciliación, efectivo o Bizum.
- **Certificado**: documento imprimible que acredita una o varias Donaciones conforme al art. 24 de la Ley 49/2002.
- **Certificado_Individual**: Certificado de una única Donacion.
- **Certificado_Anual**: Certificado que agrupa las Donaciones de un Donante en un ejercicio fiscal.
- **Numero_Certificado**: identificador único de un Certificado.
- **Identificador_Fiscal**: NIF, NIE o CIF.
- **Validador_NIF**: componente del dominio que valida un Identificador_Fiscal.
- **Donacion_Periodica**: Donacion programada con periodicidad mensual o anual.
- **Dashboard**: cuadro de mando de impacto del Portal_Publico.
- **Simulador_IRPF**: herramienta que calcula la deducción estimada del IRPF de un Donante.
- **Donante_Recurrente**: Donante que cumple el criterio de recurrencia definido en la configuración del Simulador_IRPF.
- **Exportador_182**: componente que genera el fichero de datos para el modelo 182.
- **Exportador_PDF**: componente que genera un Certificado en formato PDF.
- **Consentimiento**: registro de aceptación de la política de privacidad, con la versión aceptada.
- **Textos_Legales**: aviso legal y política de privacidad, marcados como orientativos (borrador).
- **Base_Datos**: base SQLite de la Aplicación.

## Requirements

### Requirement 1: RF-01 Ficha de la entidad (Núcleo)

**User Story:** Como personal de la ONG, quiero mantener la ficha de la entidad, para que los certificados incluyan sus datos fiscales correctos.

#### Acceptance Criteria

1. THE Panel_Admin SHALL permitir guardar la denominación, el NIF, el domicilio y el indicador de acogida al régimen fiscal de la Ley 49/2002 (sí/no) de la Entidad.
2. IF el NIF de la Entidad no supera el Validador_NIF, THEN THE Aplicación SHALL rechazar el guardado y mostrar un mensaje de error asociado al campo.
3. IF falta la denominación, el NIF o el domicilio, THEN THE Aplicación SHALL rechazar el guardado y mostrar un mensaje de error asociado a cada campo vacío.
4. THE Aplicación SHALL mantener una única ficha de Entidad.
5. WHILE la Entidad no está acogida al régimen fiscal de la Ley 49/2002, THE Aplicación SHALL impedir la emisión de Certificados.

### Requirement 2: RF-02 Alta y edición de donantes (Núcleo)

**User Story:** Como personal de la ONG, quiero dar de alta y editar donantes, para asociarles donaciones con datos fiscales válidos.

#### Acceptance Criteria

1. THE Panel_Admin SHALL permitir crear un Donante con nombre y apellidos o razón social, Identificador_Fiscal y domicilio fiscal.
2. THE Panel_Admin SHALL permitir editar los datos de un Donante existente.
3. IF el Identificador_Fiscal de un Donante no supera el Validador_NIF, THEN THE Aplicación SHALL rechazar el guardado y mostrar un mensaje de error asociado al campo.
4. IF el Identificador_Fiscal ya pertenece a otro Donante, THEN THE Aplicación SHALL rechazar el guardado y mostrar un mensaje de error asociado al campo.
5. IF falta el nombre o razón social o el domicilio fiscal, THEN THE Aplicación SHALL rechazar el guardado y mostrar un mensaje de error asociado a cada campo vacío.
6. THE Panel_Admin SHALL mostrar el Identificador_Fiscal parcialmente enmascarado en los listados de Donantes.

### Requirement 3: RF-03 Registro de donaciones en dinero (Núcleo)

**User Story:** Como personal de la ONG, quiero registrar donaciones en dinero, para llevar el control de lo recaudado.

#### Acceptance Criteria

1. THE Panel_Admin SHALL permitir registrar una Donacion con Donante, fecha, importe y Forma_Pago.
2. IF el importe de una Donacion es menor o igual que cero, THEN THE Aplicación SHALL rechazar el registro y mostrar un mensaje de error asociado al campo.
3. IF el importe de una Donacion tiene más de dos decimales, THEN THE Aplicación SHALL rechazar el registro y mostrar un mensaje de error asociado al campo.
4. IF la Forma_Pago no es una de las cinco permitidas, THEN THE Aplicación SHALL rechazar el registro.
5. IF la fecha de una Donacion es posterior a la fecha actual, THEN THE Aplicación SHALL rechazar el registro y mostrar un mensaje de error asociado al campo.
6. IF el Donante indicado no existe, THEN THE Aplicación SHALL rechazar el registro.
7. THE Aplicación SHALL almacenar los importes sin pérdida de precisión decimal.

### Requirement 4: RF-04 Certificado individual imprimible (Núcleo)

**User Story:** Como donante, quiero un certificado imprimible de mi donación, para justificar la deducción en el IRPF.

#### Acceptance Criteria

1. WHEN el personal de la ONG solicita el Certificado_Individual de una Donacion, THE Aplicación SHALL generar un Certificado con un Numero_Certificado único.
2. THE Certificado SHALL incluir el NIF y los datos identificativos del Donante y de la Entidad.
3. THE Certificado SHALL incluir la mención expresa de que la Entidad está incluida entre las entidades beneficiarias del mecenazgo según la Ley 49/2002.
4. THE Certificado SHALL incluir la fecha y el importe de la Donacion.
5. THE Certificado SHALL incluir la mención expresa del carácter irrevocable de la Donacion.
6. THE Certificado SHALL incluir la fecha de emisión.
7. THE Certificado SHALL incluir el destino que la Entidad dará a la Donacion en cumplimiento de su finalidad específica.
8. WHEN se solicita de nuevo el Certificado_Individual de una Donacion ya certificada, THE Aplicación SHALL devolver el Certificado existente con el mismo Numero_Certificado.
9. THE Aplicación SHALL ofrecer una vista del Certificado con estilos de impresión sin elementos de navegación.
10. IF la Entidad no está acogida al régimen fiscal de la Ley 49/2002, THEN THE Aplicación SHALL rechazar la emisión del Certificado.

### Requirement 5: RF-05 Portal público, alta de donante, donación y descarga (Núcleo)

**User Story:** Como persona donante, quiero una página pública donde conocer a la ONG, darme de alta, donar y descargar mi certificado, para gestionar mi donativo sin intervención del personal.

#### Acceptance Criteria

1. THE Portal_Publico SHALL mostrar el logo, la misión y los datos de contacto de la Entidad.
2. THE Portal_Publico SHALL permitir a una persona darse de alta como Donante.
3. WHEN una persona completa el alta de Donante, THE Portal_Publico SHALL permitir registrar una Donacion asociada a ese Donante.
4. WHEN el Donante registra una Donacion desde el Portal_Publico, THE Portal_Publico SHALL ofrecer la descarga del Certificado_Individual de esa Donacion.
5. THE Dashboard SHALL mostrar el total recaudado, el número de Donantes y la evolución mensual de lo recaudado.
6. THE Dashboard SHALL mostrar la evolución mensual también en una tabla con caption, como alternativa textual a cualquier gráfico.
7. THE Portal_Publico SHALL aplicar a las altas y donaciones las mismas validaciones que el Panel_Admin.
8. THE Dashboard SHALL excluir de sus cifras cualquier dato personal identificable de los Donantes.

### Requirement 6: RF-06 Certificado anual por donante y ejercicio (Mejora)

**User Story:** Como donante, quiero un certificado anual, para presentar un único justificante por ejercicio.

#### Acceptance Criteria

1. WHEN se solicita el Certificado_Anual de un Donante y un ejercicio, THE Aplicación SHALL generar un Certificado con el importe total y el detalle de las Donaciones de ese ejercicio.
2. THE Certificado_Anual SHALL incluir los mismos elementos obligatorios que el Certificado_Individual, con el importe total en lugar de un único importe.
3. IF el Donante no tiene Donaciones en el ejercicio solicitado, THEN THE Aplicación SHALL rechazar la emisión y mostrar un mensaje explicativo.
4. WHEN se solicita de nuevo un Certificado_Anual ya emitido para el mismo Donante y ejercicio, THE Aplicación SHALL devolver el Certificado existente con el mismo Numero_Certificado.
5. WHEN se registra una Donacion en un ejercicio con Certificado_Anual ya emitido, THE Aplicación SHALL avisar al personal de la ONG de que el Certificado_Anual debe reemitirse.

### Requirement 7: RF-07 Exportación a PDF (Mejora)

**User Story:** Como donante, quiero descargar el certificado en PDF, para guardarlo o enviarlo.

#### Acceptance Criteria

1. WHEN se solicita la exportación de un Certificado a PDF, THE Exportador_PDF SHALL generar un fichero PDF con el mismo contenido que la vista imprimible.
2. THE Exportador_PDF SHALL funcionar sin servicios externos.
3. IF la generación del PDF falla, THEN THE Aplicación SHALL mostrar un mensaje de error y ofrecer la vista imprimible como alternativa.

### Requirement 8: RF-08 Donaciones periódicas e histórico (Mejora)

**User Story:** Como personal de la ONG, quiero registrar donaciones periódicas y ver el histórico de cada donante, para gestionar donantes recurrentes.

#### Acceptance Criteria

1. THE Panel_Admin SHALL permitir definir una Donacion_Periodica con Donante, importe, Forma_Pago, periodicidad mensual o anual, y fecha de inicio.
2. WHEN el personal de la ONG ejecuta la generación de periódicas, THE Aplicación SHALL registrar una Donacion por cada periodo vencido y aún no registrado.
3. WHEN la generación de periódicas se ejecuta dos veces sin cambios de fecha, THE Aplicación SHALL registrar las mismas Donaciones que tras la primera ejecución.
4. THE Panel_Admin SHALL permitir finalizar una Donacion_Periodica.
5. THE Panel_Admin SHALL mostrar el histórico de Donaciones de un Donante ordenado por fecha.
6. IF el importe de una Donacion_Periodica no cumple las reglas de importe de RF-03, THEN THE Aplicación SHALL rechazar su alta.

### Requirement 9: RF-09 Simulador de deducción IRPF (Desafío)

**User Story:** Como donante, quiero simular mi deducción en el IRPF, para conocer el ahorro fiscal de mis donativos.

#### Acceptance Criteria

1. WHEN un Donante introduce o selecciona un ejercicio, THE Simulador_IRPF SHALL calcular la deducción estimada a partir de sus Donaciones de ese ejercicio.
2. THE Simulador_IRPF SHALL leer los porcentajes y tramos de deducción de parámetros configurables por ejercicio, con referencia a la normativa vigente.
3. THE Simulador_IRPF SHALL identificar a un Donante como Donante_Recurrente cuando cumple el criterio de recurrencia configurado.
4. WHERE un Donante es Donante_Recurrente, THE Simulador_IRPF SHALL aplicar el porcentaje incrementado previsto en la configuración.
5. THE Simulador_IRPF SHALL indicar que el resultado es orientativo y no sustituye a la declaración oficial.
6. IF no existe configuración de deducción para el ejercicio solicitado, THEN THE Simulador_IRPF SHALL mostrar un mensaje explicativo sin calcular importe.

### Requirement 10: RF-10 Exportación para el modelo 182 (Desafío)

**User Story:** Como personal de la ONG, quiero exportar los datos del modelo 182, para presentar la declaración informativa de donativos.

#### Acceptance Criteria

1. WHEN el personal de la ONG solicita la exportación para un ejercicio, THE Exportador_182 SHALL generar un fichero con un registro por Donante con importe donado en ese ejercicio.
2. THE Exportador_182 SHALL incluir en cada registro el Identificador_Fiscal, el nombre o razón social y el importe total del Donante.
3. THE Exportador_182 SHALL excluir los Donantes sin Donaciones en el ejercicio.
4. IF algún Donante incluido tiene datos obligatorios incompletos, THEN THE Exportador_182 SHALL cancelar la exportación y listar los Donantes afectados.
5. THE Exportador_182 SHALL indicar en la documentación que el fichero requiere revisión frente al diseño de registro oficial vigente.

### Requirement 11: RNF-01 Accesibilidad WCAG 2.1 AA

**User Story:** Como persona usuaria con discapacidad, quiero que todas las pantallas sean accesibles, para usar la Aplicación con autonomía.

#### Acceptance Criteria

1. THE Aplicación SHALL declarar `lang="es"` en el elemento html de cada página.
2. THE Aplicación SHALL incluir un único h1 y una jerarquía de encabezados sin saltos en cada página.
3. THE Aplicación SHALL incluir los landmarks header, nav, main y footer, y un enlace "Saltar al contenido" en cada página.
4. THE Aplicación SHALL permitir el uso completo con teclado y mostrar un foco visible con contorno de al menos 3 px.
5. THE Aplicación SHALL cumplir un contraste mínimo de 4,5:1 en texto y 3:1 en componentes de interfaz.
6. THE Aplicación SHALL asociar cada campo de formulario con un label mediante for.
7. IF un campo de formulario es inválido, THEN THE Aplicación SHALL mostrar un error en texto asociado con aria-describedby y role="alert".
8. THE Aplicación SHALL incluir atributo alt en toda imagen, vacío cuando sea decorativa.
9. THE Aplicación SHALL incluir caption y th con scope en toda tabla.
10. THE Aplicación SHALL ofrecer objetivos táctiles de al menos 44x44 px.
11. WHILE el usuario tiene activada la preferencia prefers-reduced-motion, THE Aplicación SHALL desactivar animaciones y transiciones.
12. THE Aplicación SHALL mantener todo el contenido y funcionalidad con zoom al 200%.

### Requirement 12: RNF-02 Responsive desde 320 px

**User Story:** Como persona usuaria móvil, quiero usar la Aplicación en pantallas pequeñas, para gestionar donaciones desde cualquier dispositivo.

#### Acceptance Criteria

1. THE Aplicación SHALL mostrar todas las páginas sin scroll horizontal desde 320 px de ancho.
2. THE Aplicación SHALL definir los estilos base para móvil y ampliarlos con breakpoints de tableta (768 px) y escritorio (1024 px).
3. WHILE el ancho de pantalla es inferior al breakpoint de tableta, THE Aplicación SHALL mostrar las tablas como tarjetas apiladas con la etiqueta de cada dato.

### Requirement 13: RNF-03 RGPD, LOPDGDD y LSSI

**User Story:** Como persona donante, quiero que se traten mis datos conforme a la normativa, para confiar en la ONG.

#### Acceptance Criteria

1. THE Aplicación SHALL enlazar los Textos_Legales en el footer de todas las páginas.
2. THE Textos_Legales SHALL indicar que son orientativos (borrador).
3. THE Aplicación SHALL mostrar en todo formulario de datos personales la información básica de protección de datos: responsable, finalidad, base jurídica y derechos.
4. THE Aplicación SHALL mostrar la casilla de consentimiento sin marcar por defecto en todo formulario de datos personales.
5. IF la casilla de consentimiento no está marcada, THEN THE Aplicación SHALL rechazar el envío del formulario de datos personales.
6. WHEN una persona acepta el Consentimiento, THE Aplicación SHALL registrar la fecha y la versión de la política de privacidad aceptada.
7. THE Aplicación SHALL recoger solo los datos estrictamente necesarios para registrar Donantes y Donaciones.
8. THE Aplicación SHALL mostrar el Identificador_Fiscal enmascarado en todos los listados.
9. THE Aplicación SHALL incluir en los Textos_Legales los datos identificativos del responsable exigidos por la LSSI, con valores ficticios.

### Requirement 14: RNF-04 Datos sintéticos

**User Story:** Como responsable del proyecto, quiero que todos los datos sean ficticios, para no exponer datos personales reales.

#### Acceptance Criteria

1. THE Aplicación SHALL cargar únicamente datos sintéticos desde el script de seed.
2. THE script de seed SHALL generar Identificadores_Fiscales que superen el Validador_NIF y pertenezcan a un rango no asignado a personas reales.
3. THE Aplicación SHALL indicar en el Portal_Publico que Unicef es un caso ficticio y no oficial.

### Requirement 15: RNF-05 Ejecución local

**User Story:** Como desarrollador, quiero ejecutar todo en localhost, para no depender de servicios cloud.

#### Acceptance Criteria

1. THE Aplicación SHALL ejecutarse en localhost sin servicios cloud.
2. THE Aplicación SHALL leer su configuración y secretos únicamente de variables de entorno.
3. THE Aplicación SHALL incluir un fichero .env.example sin valores reales y excluir .env del control de versiones.
4. THE Aplicación SHALL ejecutar las consultas a la Base_Datos de forma siempre parametrizada.

### Requirement 16: RNF-06 Código modular y comentado

**User Story:** Como desarrollador, quiero un código modular y comentado, para mantenerlo con facilidad.

#### Acceptance Criteria

1. THE Aplicación SHALL organizarse en las carpetas definidas en el steering structure.
2. THE Aplicación SHALL mantener las reglas de negocio en domain, los casos de uso en services y la lógica de petición en routes.
3. THE Aplicación SHALL incluir docstring en español en cada módulo, clase y función.
4. THE Aplicación SHALL definir las constantes de configuración con nombre en config.py.
5. THE Aplicación SHALL incluir comentarios de motivo en las reglas fiscales y de validación.
