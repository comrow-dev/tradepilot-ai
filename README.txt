TRADEPILOT AI – MISSION CONTROL FAS 1

Filer:
- backend/agent_runtime.py
- apply_mission_control.py

Installera:
1. Packa upp ZIP i projektroten (där mappen backend finns).
2. Kontrollera att agent_runtime.py ligger i backend/.
3. Kör: python apply_mission_control.py
4. Kontrollera ändringarna och pusha till GitHub.
5. Efter Render-deploy: testa /api/agents, /api/activity och /api/scan.

Detta ersätter simulerade agentstatusar och exempelposter med händelser från
verkliga milstolpar i den befintliga scannerpipen. En parallell scan avvisas.

Begränsningar:
- Det här är status för verkliga pipeline-steg, inte åtta fristående AI-modeller.
- Tillståndet ligger i processminnet och delas inte mellan flera workers/instanser.
- Ingen ny API-nyckel eller betald datakälla krävs.
- Installationsskriptet gör först exakta ankarkontroller och AST-kontroll.
  Om något ankare inte matchar avbryter det innan källfiler skrivs.
- Backup av main.py och pipeline.py skapas vid installation.
