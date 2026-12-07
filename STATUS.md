# STATUS — Galaxy J5 (SM-J500M / j5lte)

Atualizado em 06/12/2026 (BRT). Registro técnico permanente do projeto; atualizar após cada investigação, build e teste. **Estado: kernel original funcional; experimental v0.1 não inicializou; causa não isolada.** Prioridade: reproduzir o kernel funcional antes de implementar overclock ou outras alterações. Não compilar ou gravar sem autorização; bridge dispensado nesta etapa.

## 1. Dispositivo e referência funcional

- Samsung SM-J500M (j5lte), Qualcomm MSM8916 / Snapdragon 410, ARMv7 (kernel ARM32), Adreno 306.
- Bootloader J500MUBU1BRD1, Android 7.1.2, RR-N-v5.8.5-20170926-j5lte-Unofficial. SELinux Enforcing.
- Registro ADB anterior fornecido pelo usuário: `Linux 3.10.107-ByeBye™ (HassanSardar@Final-Destination™) (gcc version 4.9 20150123 (prerelease) (GCC)) #1 SMP PREEMPT Tue Sep 26 03:51:39 UTC 2017`.
- /proc/config.gz indisponível. Backup local conhecido: `boot-byebye-original.img` (13 MiB); SHA-256 original ainda a recuperar.
- ROM publicada pelo autor em 26/09/2017: https://androidfilehost.com/?fid=889964283620753628 — RR-N-v5.8.5-20170926-j5lte-Unofficial.zip, 357,2 MB, MD5 publicado 2f60dd5bc6249862edaa55a8b84212cb. ZIP ainda não baixado nem verificado nesta investigação; permite recuperar boot.img e eventuais módulos.
- Perfil do autor: https://github.com/HassanSardar e https://androidfilehost.com/?uid=385035244224394135&w=profile.

## 2. Baseline experimental v0.1

- [Workflow fixado](https://github.com/bakkayu/j5-custom-kernel/blob/e18d7a1898687df895bb2f280707b08fae330af6/.github/workflows/build-kernel.yml); [build #3](https://github.com/bakkayu/j5-custom-kernel/actions/runs/47516422259) concluído em 05/12/2026; job 145662873991.
- Kernel Galaxy-MSM8916/android_kernel_samsung_msm8916, cm-14.1, commit `a31e07e8e7eb5b44512a12fd01ebef274c654561` (Linux 3.10.108, Makefile confirmado).
- Toolchain LineageOS/android_prebuilts_gcc_linux-x86_arm_arm-linux-androideabi-4.9, cm-14.1, commit `48ef1e67aa261116d2c244a52a30b8ba044399ff`. GCC `4.9 20150123 (prerelease)` (log confirmado). PREFIX `arm-linux-androideabi-`; ARCH=arm; Ubuntu 22.04, HOSTCC="gcc -fcommon".
- Binutils/as/ld.bfd/objdump: 2.25.51.20141117, identificados por strings dos binários do commit; caminhos internos Google buildbot. Executável ld efetivamente selecionado e ld.gold ainda não confirmados. O commit de 02/10/2016 adiciona symlink readelf; não identifica revisão original da ROM.
- Config: `make HOSTCC="gcc -fcommon" msm8916_sec_defconfig VARIANT_DEFCONFIG=msm8916_sec_j5lte_eur_defconfig SELINUX_DEFCONFIG=selinux_defconfig`; verificações MACH_J5LTE_EUR_OPEN, ARCH_MSM8916 e MSM_KGSL. Dois patches de inclusão local (camera CSID e painel S6D7AA0X62_BV050HDM). Compilados zImage e dtbs; ELF32 ARM EABI5. Artefatos brutos j5lte-kernel-v0.1-raw, logs j5lte-build-logs.
- Histórico: boot-j5-custom-v0.1.img ficou na tela Samsung; original restaurado; sem log da falha. SHA-256 histórico da imagem modificada: `f7c7a474a40d6ebe41c3745d16f9786439977071c720aaeecb0b49c2d7e46a35` (não recalculado nesta investigação). Ramdisk e DT original reportados como preservados, não verificados byte a byte aqui. V0.2 J5: existência/identidade/resultado não comprovados; não confundir com SM-T210.

## 3. Investigação da origem do ByeBye

**Candidato forte, NÃO confirmação da revisão exata:** https://github.com/HassanSardar/kernel_samsung_j5lte/tree/cm-14.1.
- Branch cm-14.1: Linux 3.10.107. cm-14.1-new, skykernel, LA.BR.1.2.7_rb1.7: 3.10.49.
- Histórico padrão retornado pelo GitHub: c4971412ad12d41c4c8bbb08fe95e88e87b107a3 (30/07/2017, makefile: Disable panic on bug); f2abfcc900ea353e6ab776e29b5dedb1323ef740 (config: R5 time); 6096dbc29c572cd75d60f0809efd6feada6d81bb (merge v3.10.107). Estes precedem a ROM de setembro; confirmar relação com branch/revisão exata.
- [Makefile](https://github.com/HassanSardar/kernel_samsung_j5lte/blob/cm-14.1/Makefile): CROSS_COMPILE ?= /opt/toolchains/arm-eabi-4.7/bin/arm-eabi-.
- [Device tree j5ltexx](https://github.com/HassanSardar/android_device_samsung_j5ltexx/blob/cm-14.1/BoardConfig.mk): TARGET_KERNEL_CONFIG := lineageos_j5nlte_defconfig; TARGET_KERNEL_SOURCE := kernel/samsung/j5lte; assert j5lte,j5nlte,j5lteub,j5ltedx,j5yltedo; boot partition 13631488 bytes.
- [BoardConfigCommon.mk](https://github.com/HassanSardar/android_device_samsung_j5-common/blob/cm-14.1/BoardConfigCommon.mk): KERNEL_TOOLCHAIN := $(ANDROID_BUILD_TOP)/prebuilts/gcc/linux-x86/arm/arm-eabi-4.8/bin; TARGET_KERNEL_CROSS_COMPILE_PREFIX := arm-eabi-. Esses defaults não batem com GCC 4.9 do binário instalado; não são prova da toolchain real. ARCH arm; base 0x80000000, kernel offset 0x00008000, ramdisk offset 0x02000000, tags offset 0x01e00000, pagesize 2048, DT separado, DTBTOOL -2, mkbootimg custom hardware/samsung/mkbootimg.mk. Comparar ao header original antes de usar.
- [Defconfig candidato](https://github.com/HassanSardar/kernel_samsung_j5lte/blob/cm-14.1/arch/arm/configs/lineageos_j5nlte_defconfig): CONFIG_LOCALVERSION="-SoUnd001-R5"; IKCONFIG e MODULES desativados; ARCH_MSM8916, MACH_J5NLTE_EUR_OPEN e MSM_KGSL ativos. Nome e variante de máquina diferentes do baseline; não prova config do ByeBye. Não renomear apenas para simular correspondência.
- [Manifesto histórico multi-dispositivo](https://github.com/HassanSardar/local_manifests-OLD-GrandPrime/blob/GP-J5-GPVE-J7-A6K/local_manifest.xml): aponta j5-Dev/kernel_samsung_j5lte cm-14.1-new; consulta direta retornou 404. Manifesto RR-N disponível não inclui J5. Buscar forks/arquivos históricos e manifests específicos de setembro. Busca de commits/código "ByeBye" no repo candidato sem resultados; build.sh não encontrado.
- GCC original e experimental apresentam a MESMA string. Prefixo efetivo, origem/revisão e as/ld/binutils originais ainda desconhecidos. Comparar binários/hashes de toolchains AOSP 4.9 da época antes de trocar. Não assumir GCC 4.7 como solução do J5 apenas pelo sucesso do T210.

## 4. Próximas etapas (sem executar nesta etapa)

1. Localizar histórico e forks do kernel do autor, confirmar commit do ByeBye de setembro de 2017, script de build e manifestos. Buscar alterações LOCALVERSION, referências a GCC 4.9 e configurações específicas do J500M. Se não localizado, usar cm-14.1 do autor como candidato explicitamente não idêntico.
2. Recuperar ROM original e validar MD5, extrair boot.img, comparar com backup local por componentes (backup de partição pode conter padding). Procurar IKCONFIG dentro do zImage descomprimido, identificar DT/QCDT, cmdline, endereços, offsets, page size, ID e SEANDROIDENFORCE; confirmar variantes de placa e módulos. Não pressupor que /proc/config.gz ausente prova IKCONFIG desativado.
3. Auditar v0.1 (header, kernel, ramdisk, DTB, alinhamento, limites, hashes); se necessário, validar round-trip sem alteração de componentes antes de testar qualquer novo kernel.
4. Preparar baseline a partir da fonte/configuração candidata mais próxima, sem OC, com referências fixadas e artefatos reproduzíveis; não confundir sucesso de CI com boot funcional.
5. Experimento isolado de toolchain somente se houver divergência de binários: manter commit, patches, .config (SHA-256), host, flags, ramdisk/DTB/header e empacotador; registrar gcc -v, as/ld/objdump --version e hashes. AOSP 4.9 da época como candidato, não GCC 4.7 automaticamente.
6. Após autorização separada para testes físicos: preservar backup restaurável; registrar resultado, logs de falha disponíveis e hash da imagem efetivamente usada. Só depois de baseline funcional adicionar OC CPU/GPU incrementalmente.

## 5. Lições e limites

- SM-T210: usuário reportou boot resolvido trocando Linaro GCC 4.9.4 por AOSP GCC 4.7 sem outras variáveis. J500M é diferente: versão GCC reportada coincide, código/configuração divergem.
- Hipóteses abertas: fonte/configuração/variante de placa; DTB incompatível; empacotamento; diferenças de revisão de toolchain; não há causa demonstrada.
- 06/12/2026: investigação remota de leitura, exceto criação deste STATUS.md autorizada pelo usuário. Nenhuma compilação, alteração de código, ADB ou gravação no dispositivo. Sem acesso aos arquivos locais; bridge não utilizado. Este repositório é público: registrar evidências técnicas, não publicar dados privados ou binários de terceiros sem autorização.
