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

set "PROJECT=bedroom"

rem === Percorsi da modificare ===
rem Cartella dove hai estratto lo zip di COLMAP (contiene COLMAP.bat, bin\ e plugins\)
set "COLMAP_DIR=C:\Users\cltgp\Downloads\colmap-x64-windows-cuda"
rem Root del progetto: deve contenere la cartella images\
set "DATA_PATH=C:\Users\cltgp\Progetti\gaussian_things\%PROJECT%"

rem === Modello della camera ===
rem OPENCV: obiettivo normale, stima la distorsione (k1, k2, p1, p2).
rem         gsplat la legge e raddrizza le immagini da solo.
rem OPENCV_FISHEYE: obiettivo fisheye.
rem PINHOLE: solo per immagini gia' senza distorsione (es. render, foto raddrizzate).
set "CAMERA_MODEL=OPENCV"

rem Tutte le foto con stesso zoom e stesso fuoco -> una sola camera condivisa.
rem Se hai gruppi di foto con focali diverse, mettili in sottocartelle di images\
rem e sostituisci con: set "CAMERA_GROUPING=--ImageReader.single_camera_per_folder 1"
set "CAMERA_GROUPING=--ImageReader.single_camera 1"

rem === Calibrazione nota (facoltativa) ===
rem Di default COLMAP stima da solo focale, centro ottico e distorsione.
rem Se hai calibrato l'obiettivo (stessa risoluzione e stesso fuoco delle foto),
rem togli "rem" dalle due righe "set" qui sotto e metti i tuoi valori.
rem L'ordine dei valori dipende dal modello; per OPENCV: fx,fy,cx,cy,k1,k2,p1,p2
set "CAMERA_PARAMS="
set "FIX_INTRINSICS="
rem set "CAMERA_PARAMS=--ImageReader.camera_params "fx,fy,cx,cy,k1,k2,p1,p2""
rem set "FIX_INTRINSICS=--GlobalMapper.ba_refine_focal_length 0 --GlobalMapper.ba_refine_principal_point 0 --GlobalMapper.ba_refine_extra_params 0"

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
echo === [1/3] Feature extraction (modello camera: %CAMERA_MODEL%) ===
"%COLMAP_EXE%" feature_extractor ^
    --database_path "%DB_PATH%" ^
    --image_path "%IMAGE_PATH%" ^
    %CAMERA_GROUPING% ^
    --ImageReader.camera_model %CAMERA_MODEL% ^
    %CAMERA_PARAMS% ^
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
    --output_path "%SPARSE_PATH%" ^
    %FIX_INTRINSICS%
if errorlevel 1 goto :errore

rem Mapper incrementale classico (piu' lento), in alternativa al global mapper.
rem Con una calibrazione nota, per bloccarla qui usa le stesse opzioni con il
rem prefisso Mapper. invece di GlobalMapper. (es. --Mapper.ba_refine_focal_length 0)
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
