# Reservas de recursos compartidos

Trabajo de máster: partiendo de la aplicación ya hecha, crear un entorno de pruebas completo (unitarias, de integración y de interfaz). Todo el código de las pruebas lo genera Claude y Raúl lo dirige. El diseño de la aplicación está en `docs/enunciado.md`, `docs/requisitos.md` y `docs/diagramas/`.

## Cómo trabajar
- No trabajes de forma autónoma: haz lo que pide cada mensaje y para. No planifiques la aplicación, no encadenes pasos y no uses subagentes.
- No instales dependencias, no arranques servidores y no pruebes lo que generas. Da los comandos y los ejecuta Raúl; si algo falla, él te pega el error.
- El diseño es de Raúl. Si el código necesita algo que no está en `docs/`, pregunta antes.
- Pregunta antes de añadir una dependencia, borrar código o tocar algo que no se ha pedido.
- Si te apartas de lo pedido, dilo al terminar.
- No cambies el código de la aplicación (`src/`) para que pase un test. Arreglar el proyecto no es el objetivo de este trabajo.

## Pruebas
- Ficheros de prueba con el nombre `*_test.py`, como `smoke_test.py`.
- Cobertura de las unitarias y las de integración, con ramas, desde `src/backend`: `pytest -m "unit or integration" --cov=app --cov-branch --cov-report=term-missing --cov-report=html`. El informe HTML queda en `src/backend/htmlcov/index.html`. `seed.py` no se mide (ver `src/backend/.coveragerc`).

## Git
- Trabaja y haz commit en la rama `GCA-A2`, sin crear otras ramas, salvo que Raúl pida otra cosa.

## Nombres
- Nombres del dominio en español: `Reserva`, `Recurso`, `motivo_rechazo`...
- Capas en inglés: `controller`, `service`, `repository` y `model` en el backend; `presentation`, `data` y `model` en el frontend.
- Módulos del enunciado, iguales en las dos partes: `usuarios`, `recursos`, `reservas` y `common`.
