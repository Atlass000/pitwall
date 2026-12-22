% Base MATLAB. Reconstruct the battery balance independently using exported speed.
A = readtable(fullfile(fileparts(mfilename('fullpath')),'energy_lap.csv'));
v = [42; A.speed_ms]; dt = 0.1; cap = 4e6; e = 0.60*cap;
study = jsondecode(fileread(fullfile(fileparts(mfilename('fullpath')),'energy_summary.json')));
f = study.best.fraction;
soc = zeros(height(A),1);
for k=1:height(A)
    vm = (v(k)+v(k+1))/2;
    demand = 400*(v(k+1)^2-v(k)^2) + (0.60*vm^2+0.015*800*9.81)*vm*dt;
    rec = min([0.60*max(0,-demand),200000*dt,max(0,.92*cap-e)/.86]);
    motor = min([f*max(0,demand),220000*dt,max(0,e-.12*cap)*.91]);
    e = e + .86*rec - motor/.91;
    soc(k) = 100*e/cap;
end
assert(max(abs(soc-A.soc_pct)) < 1e-6,'Python and MATLAB disagree')
tiledlayout(3,1)
nexttile; plot(A.time_s,A.speed_ms); ylabel('Speed (m/s)'); grid on
nexttile; plot(A.time_s,soc); ylabel('SoC (%)'); grid on
nexttile; plot(A.time_s,A.net_battery_kW); ylabel('Battery (kW)'); xlabel('Time (s)'); grid on
