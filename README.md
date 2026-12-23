# Nova Exiles

[Descargar para Windows y Android](https://novaexiles.com/) · [Todas las versiones de prueba](https://github.com/makotarifa/nova-exiles-releases/releases)

En Windows abre el instalador .exe de la release. Si solo hay ZIP, extrae su contenido y abre NovaExiles.exe. En Android utiliza el APK ARM64.

## Verificar la descarga

Descarga la clave pública de este repositorio y los archivos SHA256SUMS y SHA256SUMS.sig de la misma versión. En la carpeta de descarga ejecuta con OpenSSL y GNU coreutils:

```sh
openssl dgst -sha256 -verify windows-release.pub -signature SHA256SUMS.sig SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS
```

El ZIP también incluye una firma separada como archivo .zip.sig en la publicación. Esta firma se comprueba con OpenSSL. El ejecutable no lleva un certificado Authenticode. El APK tiene firma de Android.
