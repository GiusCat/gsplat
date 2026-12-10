@echo off
setlocal

rem ===================================================================
rem  COLMAP: feature extraction + matching + global mapper (ex GLOMAP)
rem  Richiede COLMAP 4.x (zip "colmap-x64-windows-cuda" dalle release
rem  GitHub). GLOMAP separato non serve piu': e' integrato in COLMAP.
rem  Funziona anche con percorsi che contengono spazi.
rem
rem  Uso:
rem    run_colmap_adjusted.bat                  usa DATA_PATH qui sotto
rem    run_colmap_adjusted.bat "C:\...\scena"   usa la cartella passata
rem    (oppure trascina la cartella del progetto sopra questo file)
rem ===================================================================

rem === Percorsi da modificare ===
rem Cartella dove hai estratto lo zip di COLMAP (contiene COLMAP.bat, bin\ e plugins\)
set "COLMAP_DIR=C:\Users\Giuseppe Catalano\Downloads\colmap-x64-windows-cuda"
rem Root del progetto: deve contenere la cartella images\
set "DATA_PATH=C:\Users\Giuseppe Catalano\Downloads\gaussian_mouse"

if not "%~1"=="" set "DATA_PATH=%~1"

set "IMAGE_PATH=%DATA_PATH%\images"
set "DB_PATH=%DATA_PATH%\database.db"
set "SPARSE_PATH=%DATA_PATH%\sparse"
set "COLMAP_EXE=%COLMAP_DIR%\bin\colmap.exe"

rem Stesso ambiente che prepara COLMAP.bat, ma chiamando colmap.exe direttamente:
rem COLMAP.bat si rompe con argomenti tra virgolette che contengono spazi.
set "PATH=%COLMAP_DIR%\bin;%PATH%"
set "QT_PLUGIN_PATH=%COLMAP_DIR%\plugins;%QT_PLUGIN_PATH%"

if not exist "%COLMAP_EXE%" goto :no_colmap
if not exist "%IMAGE_PATH%\" goto :no_images
if not exist "%SPARSE_PATH%\" mkdir "%SPARSE_PATH%"

echo.
echo === [1/3] Feature extraction ===
"%COLMAP_EXE%" feature_extractor ^
    --database_path "%DB_PATH%" ^
    --image_path "%IMAGE_PATH%" ^
    --ImageReader.single_camera 1 ^
    --ImageReader.camera_model PINHOLE ^
    --FeatureExtraction.use_gpu 1
if errorlevel 1 goto :errore

echo.
echo === [2/3] Exhaustive matching ===
"%COLMAP_EXE%" exhaustive_matcher ^
    --database_path "%DB_PATH%" ^
    --FeatureMatching.use_gpu 1 ^
    --FeatureMatching.guided_matching 1
if errorlevel 1 goto :errore

echo.
echo === [3/3] Global mapper ===
"%COLMAP_EXE%" global_mapper ^
    --database_path "%DB_PATH%" ^
    --image_path "%IMAGE_PATH%" ^
    --output_path "%SPARSE_PATH%"
if errorlevel 1 goto :errore

rem Mapper incrementale classico (piu' lento), in alternativa al global mapper:
rem "%COLMAP_EXE%" mapper ^
rem     --database_path "%DB_PATH%" ^
rem     --image_path "%IMAGE_PATH%" ^
rem     --output_path "%SPARSE_PATH%" ^
rem     --Mapper.init_min_tri_angle 2 ^
rem     --Mapper.init_min_num_inliers 4 ^
rem     --Mapper.abs_pose_min_num_inliers 3 ^
rem     --Mapper.abs_pose_max_error 8

echo.
echo Fatto. Ricostruzione in "%SPARSE_PATH%"
pause
exit /b 0

:no_colmap
echo [ERRORE] Non trovo "%COLMAP_EXE%". Controlla COLMAP_DIR.
goto :errore

:no_images
echo [ERRORE] Non trovo la cartella "%IMAGE_PATH%".
goto :errore

:errore
echo.
echo Interrotto: guarda il messaggio qui sopra.
pause
exit /b 1
