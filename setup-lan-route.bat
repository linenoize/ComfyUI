@echo off
REM ===========================================================================
REM  Route http://imagine.fief.lan  ->  ComfyUI on port 9443
REM
REM  DNS only maps a NAME to an IP; it cannot include a port. So after you add
REM  the router DNS record  imagine.fief.lan -> 192.168.1.208  , this script
REM  forwards inbound TCP port 80 on THIS machine to ComfyUI's port 9443.
REM  Result: other computers can just open  http://imagine.fief.lan
REM
REM  >>> RUN THIS AS ADMINISTRATOR <<<  (right-click -> Run as administrator)
REM  It is idempotent: safe to re-run. See bottom for how to undo.
REM ===========================================================================

echo Adding port proxy  0.0.0.0:80  ->  127.0.0.1:9443 ...
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=80 connectaddress=127.0.0.1 connectport=9443

echo Opening Windows Firewall for inbound TCP 80 and 9443 ...
netsh advfirewall firewall add rule name="ComfyUI HTTP 80"   dir=in action=allow protocol=TCP localport=80   >nul 2>&1
netsh advfirewall firewall add rule name="ComfyUI 9443"      dir=in action=allow protocol=TCP localport=9443 >nul 2>&1

echo.
echo Current port proxies:
netsh interface portproxy show v4tov4
echo.
echo Done. From another LAN computer, open:  http://imagine.fief.lan
echo (ComfyUI must be running -- start it with start-comfyui.bat)
echo.
echo To UNDO later, run these as admin:
echo   netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=80
echo   netsh advfirewall firewall delete rule name="ComfyUI HTTP 80"
echo   netsh advfirewall firewall delete rule name="ComfyUI 9443"
pause
