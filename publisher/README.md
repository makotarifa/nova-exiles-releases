# Publicación de clientes firmados

La etiqueta `build-<revisión>` identifica una única pareja Windows y Android. Las ejecuciones de `incoming`, programadas y manuales comparten el grupo de concurrencia `distribution`. GitHub deja terminar la ejecución activa.

- La VPS genera cada aviso en `incoming` con el árbol de `develop` y el asunto `Verify signed build <revisión>`. El publicador usa esa revisión incluso si la VPS ya limpió la cola. Las ejecuciones programadas y manuales sin revisión leen el puntero de la VPS.
- Si la versión ya está publicada, se descargan únicamente el manifiesto y las firmas desde GitHub. Se comprueban los nombres, el estado, el tamaño, las huellas SHA-256 y las firmas con la clave pública de este repositorio. La lista de versiones antiguas sin instalador está en `release.py`.
- Si aún falta, se verifica la entrega de la VPS y se comprueba de nuevo la cola antes de crear un borrador. El borrador solo se publica si coincide con el manifiesto firmado y está completo. Un borrador incompleto requiere revisión. El flujo no sobrescribe archivos ni modifica notas de versiones publicadas.
- Si falla una transferencia o dos ejecuciones intentan crear la misma versión, se vuelve a consultar GitHub. Solo se acepta como éxito una publicación completa y verificada. Si ya se comprobó el manifiesto de origen, debe ser el mismo.

## Verificación

Ejecuta `python3 -m unittest discover -s publisher -v` con Python 3.11 o superior y OpenSSL. Las pruebas generan archivos pequeños y una clave de prueba temporal. Simulan la carrera entre dos procesos sin acceder a la red.

En GitHub Actions, selecciona **Publish signed clients** en `develop`. Introduce los 12 caracteres de una versión existente en `verify_revision` para comprobarla sin publicar. Una revisión desconocida debe fallar en este modo. Dos ejecuciones para la misma versión deben acabar con `already published and verified` y conservar los identificadores de los archivos.
